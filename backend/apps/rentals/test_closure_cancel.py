from datetime import timedelta
from unittest.mock import patch

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError
from rest_framework.test import APITestCase

from apps.wallet.test_fixtures import account

from .booking_fixtures import (
    book,
    customer_fixture,
    fund_wallet,
    next_rental_day,
    set_booking_gate,
)
from .calendar import RentalCalendar
from .changes import mark_no_show
from .closures import (
    cancel_emergency_closure,
    current_closures,
    elapsed_with_return_access,
    record_emergency_closure,
    validate_open_windows,
)
from .models import EmergencyClosure, Unit
from .operation_views import scheduled_bookings, threatened_pickups
from .test_capacity import make_model

URL = "/api/v1/staff/emergency-closures/"


@override_settings(DEMO_MODE=True)
class ClosureCancelTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("closure-owner")
        cls.closer = account("closure-staff", "operations.emergency_close")
        cls.closer.first_name, cls.closer.last_name = "Tariq", "Shaheen"
        cls.closer.save(update_fields=["first_name", "last_name"])
        cls.ops = account("closure-ops", "operations")
        cls.finance = account("closure-finance", "finance")
        cls.version = set_booking_gate(account("closure-manager", "settings.manage"), True)
        cls.calendar = RentalCalendar.from_configuration(cls.version.configuration)
        cls.model = make_model("closure-camera")
        Unit.objects.create(model=cls.model, asset_no="closure-unit")
        fund_wallet(cls.owner, cls.finance, 10000)
        cls.day = next_rental_day()
        cls.opens = cls.calendar.instant(cls.day, cls.calendar.pickup_start)

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.closer)

    def close(self, start=None, hours=9):
        start = start or self.opens
        return record_emergency_closure(
            self.closer, start, start + timedelta(hours=hours), "Power failure"
        )

    def cancel(self, closure, reason="Wrong day"):
        return self.client.post(f"{URL}{closure.pk}/cancel/", {"reason": reason}, format="json")

    def test_cancelled_before_it_begins_it_stops_nothing_and_stays_in_the_record(self):
        revision = book(self.owner, self.ops, self.model, self.day)
        closure = self.close()
        now = timezone.now()
        with self.assertRaises(ValidationError):
            validate_open_windows(self.calendar, self.day, self.day)
        self.assertTrue(threatened_pickups(now).filter(pk=revision.booking_id).exists())

        answer = self.cancel(closure)
        self.assertEqual(answer.status_code, 200, answer.data)
        self.assertEqual(answer.data["cancelled_by"], "Tariq Shaheen")
        self.assertEqual(answer.data["cancel_reason"], "Wrong day")
        self.assertFalse(answer.data["can_cancel"])
        self.assertIsNone(answer.data["planned_ends_at"])

        validate_open_windows(self.calendar, self.day, self.day)
        self.assertFalse(threatened_pickups(now).filter(pk=revision.booking_id).exists())
        self.assertFalse(scheduled_bookings(now).get(pk=revision.booking_id).at_risk)
        with patch("apps.rentals.changes.timezone.now", return_value=revision.booking.no_show_at):
            self.assertTrue(mark_no_show(revision.booking_id, 1))
        listed = self.client.get(URL).data["results"]
        self.assertEqual([row["id"] for row in listed], [closure.pk])

    def test_cancelled_after_it_began_the_hours_that_passed_still_protect_the_customer(self):
        revision = book(self.owner, self.ops, self.model, self.day)
        closure = self.close()
        noon = self.opens + timedelta(hours=2)
        with patch("apps.rentals.closures.timezone.now", return_value=noon):
            answer = self.cancel(closure)
        self.assertEqual(answer.status_code, 200, answer.data)
        closure.refresh_from_db()
        self.assertEqual(closure.period.upper, noon)
        self.assertEqual(closure.planned_end, self.opens + timedelta(hours=9))
        self.assertFalse(current_closures().exists())
        # Two of three late hours were closed, so one hour counts.
        late = self.opens + timedelta(hours=3)
        self.assertEqual(elapsed_with_return_access(self.opens, late), timedelta(hours=1))
        # The customer was turned away at pickup time: no automatic no-show fee.
        with patch("apps.rentals.changes.timezone.now", return_value=revision.booking.no_show_at):
            self.assertFalse(mark_no_show(revision.booking_id, 1))
        self.assertTrue(scheduled_bookings(noon).get(pk=revision.booking_id).at_risk)
        # New bookings of the same day are open again.
        validate_open_windows(self.calendar, self.day, self.day)

    def test_a_closure_that_ended_cannot_be_cancelled(self):
        closure = self.close(hours=1)
        for moment in (closure.period.upper, closure.period.upper + timedelta(days=1)):
            with patch("apps.rentals.closures.timezone.now", return_value=moment):
                answer = self.cancel(closure)
            self.assertEqual(answer.status_code, 409)
            self.assertEqual(answer.data["code"], "closure_ended")
        closure.refresh_from_db()
        self.assertIsNone(closure.cancelled_at)

    def test_repeating_changes_nothing_and_the_same_closure_can_be_recorded_again(self):
        closure = self.close()
        self.cancel(closure)
        first = EmergencyClosure.objects.get()
        self.assertEqual(self.cancel(closure, "Another reason").status_code, 200)
        self.assertEqual(EmergencyClosure.objects.get().cancel_reason, first.cancel_reason)
        again = self.close()
        self.assertNotEqual(again.pk, closure.pk)
        self.assertEqual(self.close().pk, again.pk)
        self.assertEqual(current_closures().get(), again)

    def test_only_the_closure_grant_and_a_written_reason(self):
        closure = self.close()
        for reason in ("", "   "):
            self.assertEqual(self.cancel(closure, reason).status_code, 400)
        self.assertEqual(self.client.post(f"{URL}999999/cancel/", {"reason": "x"}).status_code, 404)
        for actor in (self.owner, self.ops, self.finance):
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get(URL).status_code, 403)
            self.assertEqual(self.cancel(closure).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.cancel(closure).status_code, 401)
        with self.assertRaises(Exception) as refused:
            cancel_emergency_closure(self.ops, closure.pk, "x")
        self.assertEqual(refused.exception.status_code, 403)
        self.assertTrue(current_closures().exists())

    def test_the_list_reads_names_in_one_query(self):
        for hours in range(1, 5):
            self.cancel(self.close(hours=hours))
        self.client.get(URL)
        with self.assertNumQueries(3):  # the grant, the count and the page
            self.assertEqual(self.client.get(URL).data["count"], 4)
