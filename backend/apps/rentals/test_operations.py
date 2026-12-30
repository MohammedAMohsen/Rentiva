from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connections, transaction
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.test import TransactionTestCase, override_settings
from django.utils import formats, timezone, translation
from PIL import Image
from rest_framework.test import APITestCase

from apps.accounts.models import OperatingState, OperatingVersion, StaffAccess
from apps.files.models import FileObject
from apps.files.services import cleanup_file, process_file
from apps.notifications.dispatch import dispatch_delivery
from apps.notifications.models import Delivery
from apps.wallet.ledger import reconcile_wallet
from apps.wallet.models import LedgerEntry
from apps.wallet.test_fixtures import account

from .booking import BookingConflict, confirm_booking
from .booking_fixtures import customer_fixture, fund_wallet, next_rental_day, set_booking_gate
from .calendar import RentalCalendar
from .changes import commit_change, mark_no_show, preview_change
from .management.commands.publish_demo_calendar import DEMO_CALENDAR
from .models import (
    Allocation,
    Booking,
    BookingChange,
    CapacityDemand,
    EmergencyClosure,
    OperationalIssue,
    PickupCode,
    ReturnRecord,
    Unit,
    UnitBlock,
)
from .operations import prepare_booking
from .pickup import handover_booking, issue_pickup_code
from .quotes import create_phone_quote
from .tasks import scan_booking_no_shows
from .test_capacity import make_model


@override_settings(DEMO_MODE=True)
class BookingOperationsTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("operations-owner")
        cls.owner.first_name = "Rental"
        cls.owner.last_name = "Customer"
        cls.owner.save(update_fields=["first_name", "last_name"])
        cls.other = customer_fixture("operations-other")
        cls.ops = account("operations-staff", "operations")
        cls.finance = account("operations-finance", "finance")
        cls.support = account("operations-support", "support")
        cls.manager = account("operations-settings", "settings.manage", "catalog.manage")
        cls.version = set_booking_gate(cls.manager, True)
        cls.calendar = RentalCalendar.from_configuration(cls.version.configuration)
        cls.model = make_model()
        cls.a = Unit.objects.create(model=cls.model, asset_no="A")
        cls.b = Unit.objects.create(model=cls.model, asset_no="B")
        cls.wallet = fund_wallet(cls.owner, cls.finance, 10000)

    def setUp(self):
        cache.clear()

    def book(self, *, owner=None, quantity=1, end=None):
        owner = owner or self.owner
        start = next_rental_day()
        quote = create_phone_quote(
            self.ops,
            owner.pk,
            start,
            end or start,
            [{"model": self.model.slug, "quantity": quantity}],
            {"kind": "personal"},
        )
        revision, created = confirm_booking(owner, quote.public_id, quote.revision, uuid4().hex)
        self.assertTrue(created)
        return revision

    def staff_path(self, revision):
        return f"/api/v1/staff/bookings/{revision.booking_id}/"

    def owner_path(self, revision):
        return f"/api/v1/bookings/{revision.booking_id}/"

    def prepare(self, revision, units, *, photos=()):
        self.client.force_authenticate(self.ops)
        slots = revision.lines.get().pricesegment_set.order_by("slot_id")
        return self.client.post(
            self.staff_path(revision) + "prepare/",
            {
                "revision": revision.sequence,
                "assignments": [
                    {
                        "slot_id": segment.slot_id,
                        "unit_id": unit.pk,
                        "condition": "Ready",
                        "accessories": ["Case"],
                        "customer_note": "Bring case back",
                        "team_note": "Check storage shelf",
                        "photos": list(photos),
                    }
                    for segment, unit in zip(slots, units, strict=True)
                ],
            },
            format="json",
        )

    def code(self, revision, prepared, *, actor=None):
        self.client.force_authenticate(actor or self.owner)
        return self.client.post(
            self.owner_path(revision) + "pickup-code/",
            {
                "revision": revision.sequence,
                "prepared_at": prepared,
                "acknowledge_condition": True,
            },
            format="json",
        )

    def handover(self, revision, code, **extra):
        self.client.force_authenticate(self.ops)
        return self.client.post(
            self.staff_path(revision) + "handover/",
            {
                "revision": revision.sequence,
                "code": code,
                "recipient_name": revision.agreement["contact"]["name"],
                **extra,
            },
            format="json",
        )

    def handed_over(self, revision, units):
        prepared = self.prepare(revision, units)
        self.assertEqual(prepared.status_code, 200, prepared.data)
        with patch("apps.rentals.pickup.timezone.now", return_value=revision.pickup_at):
            code = self.code(revision, prepared.data["prepared_at"])
            self.assertEqual(code.status_code, 201, code.data)
            result = self.handover(revision, code.data["code"])
        self.assertEqual(result.status_code, 200, result.data)
        return result

    def test_a2_preparation_preserves_the_other_booking(self):
        first = self.book()
        end = self.calendar.next_workday(next_rental_day())
        fund_wallet(self.other, self.finance, 4000)
        second = self.book(owner=self.other, end=end)
        last = CapacityDemand.objects.get(booking_id=first.booking_id).period.upper
        UnitBlock.objects.create(
            unit=self.b,
            kind=UnitBlock.Kind.MAINTENANCE,
            period=DateTimeTZRange(last + timedelta(minutes=1), last + timedelta(hours=1)),
        )
        rejected = self.prepare(first, [self.a])
        self.assertEqual(rejected.status_code, 409, rejected.data)
        self.assertEqual(rejected.data["alternatives"][0]["unit_id"], self.b.pk)
        self.assertFalse(Allocation.objects.exists())
        self.assertEqual(self.prepare(first, [self.b]).status_code, 200)
        self.assertEqual(self.prepare(second, [self.a]).status_code, 200)

    def test_pickup_isolated_visual_id_and_no_partial_effect(self):
        self.model.requires_pickup_id = True
        self.model.save(update_fields=["requires_pickup_id"])
        revision = self.book(quantity=2)
        prepared = self.prepare(revision, [self.a, self.b])
        self.assertEqual(prepared.status_code, 200, prepared.data)
        other = self.code(revision, prepared.data["prepared_at"], actor=self.other)
        self.assertEqual(other.status_code, 404, other.data)
        with patch("apps.rentals.pickup.timezone.now", return_value=revision.pickup_at):
            code = self.code(revision, prepared.data["prepared_at"]).data["code"]
            result = self.handover(revision, code)
            self.assertEqual(result.data["code"], "visual_id_required", result.data)
            Unit.objects.filter(pk=self.b.pk).update(physical_state=Unit.State.INSPECTION)
            result = self.handover(revision, code, identity_checked=True)
            self.assertEqual(result.data["code"], "unit_not_ready", result.data)
            self.assertFalse(Allocation.objects.filter(handed_over_at__isnull=False).exists())
            self.wallet.refresh_from_db()
            self.assertEqual(self.wallet.refundable_rent_minor, revision.rent_minor)
            Unit.objects.filter(pk=self.b.pk).update(physical_state=Unit.State.READY)
            result = self.handover(revision, code, identity_checked=True)
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(self.handover(revision, code, identity_checked=True).status_code, 409)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.refundable_rent_minor, 0)
        self.assertEqual(PickupCode.objects.get(booking=revision.booking).digest, "")
        self.client.force_authenticate(self.owner)
        own = self.client.get(self.owner_path(revision) + "operations/")
        self.assertEqual(own.status_code, 200, own.data)
        self.assertNotIn("team_note", own.data["allocations"][0]["inspections"][0])

    def test_pickup_reissue_keeps_failures_and_expires(self):
        revision = self.book()
        prepared = self.prepare(revision, [self.a]).data["prepared_at"]
        with patch("apps.rentals.pickup.timezone.now", return_value=revision.pickup_at):
            old = self.code(revision, prepared).data["code"]
            code = self.code(revision, prepared).data["code"]
            self.assertNotEqual(old, code)
            for _ in range(5):
                self.assertEqual(self.handover(revision, old).data["code"], "pickup_code_invalid")
            current = self.code(revision, prepared).data["code"]
            self.assertEqual(self.handover(revision, current).status_code, 429)
        with patch(
            "apps.rentals.pickup.timezone.now",
            return_value=revision.pickup_at + timedelta(minutes=30),
        ):
            self.assertEqual(self.handover(revision, current).data["code"], "pickup_code_invalid")

    def test_repeat_preparation_invalidates_acknowledgment_with_a_frozen_clock(self):
        revision = self.book()
        with patch("apps.rentals.operations.timezone.now", return_value=revision.pickup_at):
            first = self.prepare(revision, [self.a])
            code = self.code(revision, first.data["prepared_at"]).data["code"]
            second = self.prepare(revision, [self.a])
            self.assertNotEqual(first.data["prepared_at"], second.data["prepared_at"])
            outdated = self.code(revision, first.data["prepared_at"])
            self.assertEqual(outdated.data["code"], "preparation_changed")
            self.assertEqual(self.handover(revision, code).data["code"], "pickup_code_invalid")
            current = self.code(revision, second.data["prepared_at"]).data["code"]
            collected = self.handover(revision, current)
            self.assertEqual(collected.status_code, 200, collected.data)

    @override_settings(
        BOOKING_CHANGE_EMAIL_ENABLED=True, BOOKING_CONFIRMATION_EMAIL_ENABLED=False,
        NOTIFICATION_FAKE_ROOT="",
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    )
    def test_extension_receipt_shows_return_deadline_and_only_the_added_rent(self):
        original = self.book()
        self.handed_over(original, [self.a])
        next_day = self.calendar.next_workday(next_rental_day())
        preview = preview_change(
            self.owner, original.booking_id, 1, "extend", {"end_date": str(next_day)},
        )
        extended, _ = commit_change(self.owner, original.booking_id, preview.pk, "extend-mail")
        delivery = Delivery.objects.get(notification__event__kind="booking.extended")
        # The receipt goes out on its own switch, without demo mode.
        with override_settings(DEMO_MODE=False):
            dispatch_delivery(delivery.pk)
        message, = mail.outbox
        self.assertEqual(message.to, [self.owner.email])
        self.assertIn(f"/account/bookings/{original.booking_id}", message.body)
        self.assertIn(f"{(extended.rent_minor - original.rent_minor) / 100:.2f} USD", message.body)
        delivery.refresh_from_db()
        with translation.override(delivery.language):
            self.assertIn(formats.date_format(next_day, "j F Y"), message.body)
        self.assertIn("16:00", message.body)

    def test_partial_return_releases_one_slot_and_extension_preserves_old_terms(self):
        revision = self.book(quantity=2)
        handed = self.handed_over(revision, [self.a, self.b])
        allocation_id = handed.data["allocations"][0]["id"]
        unit_url = self.staff_path(revision) + f"units/{allocation_id}/"
        with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
            returned = self.client.post(unit_url + "return/")
            self.assertEqual(returned.status_code, 201, returned.data)
            replay = self.client.post(unit_url + "return/")
            self.assertEqual(replay.status_code, 200, replay.data)
            self.assertEqual(returned.data, replay.data)
            result = self.client.post(
                unit_url + "inspect/",
                {"result": "clear", "condition": "Good", "accessories": ["Case"]},
                format="json",
            )
            self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(ReturnRecord.objects.count(), 1)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_minor, 900)
        self.assertEqual(CapacityDemand.objects.get(active=True).quantity, 1)
        self.model.prices.create(version=2, daily_minor=280, deposit_minor=950)
        self.client.force_authenticate(self.owner)
        new_end = self.calendar.next_workday(next_rental_day())
        preview = self.client.post(
            self.owner_path(revision) + "preview/",
            {"revision": 1, "action": "extend", "end_date": new_end.isoformat()},
            format="json",
        )
        self.assertEqual(preview.status_code, 200, preview.data)
        added = (new_end - next_rental_day()).days * 280
        self.assertEqual(preview.data["difference"]["new_rent_minor"], str(added))
        result = self.client.post(
            self.owner_path(revision) + "changes/",
            {"preview_id": preview.data["preview_id"]},
            format="json",
            HTTP_IDEMPOTENCY_KEY="extended-once",
        )
        self.assertEqual(result.status_code, 201, result.data)
        self.assertEqual(result.data["state"], Booking.State.PARTIAL_RETURN)
        self.assertEqual(result.data["rent_minor"], str(revision.rent_minor + added))
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.refundable_rent_minor, self.wallet.held_minor), (0, 900))
        self.assertEqual(self.wallet.entries.filter(kind=LedgerEntry.Kind.RELEASE).count(), 1)
        self.assertIsNone(reconcile_wallet(self.wallet.pk))

    def test_dated_availability_after_partial_return_inspection_and_turnaround(self):
        self.model.handling_minutes = 180
        self.model.save(update_fields=["handling_minutes"])
        revision = self.book(quantity=2)
        handed = self.handed_over(revision, [self.a, self.b])
        first, second = [
            self.staff_path(revision) + f"units/{allocation['id']}/"
            for allocation in handed.data["allocations"]
        ]
        rental_day = revision.pickup_at.astimezone(self.calendar.zone).date()
        next_day = self.calendar.next_workday(rental_day)
        later_day = self.calendar.next_workday(next_day)

        def capacity(day, quantity):
            response = self.client.get("/api/v1/catalog/camera/", {
                "start_date": day.isoformat(), "end_date": day.isoformat(), "quantity": quantity,
            })
            self.assertEqual(response.status_code, 200, response.data)
            return response.data["availability"], response.data["verified_quantity"]

        self.assertEqual(capacity(next_day, 2), ("unavailable", 0))
        early_return = revision.pickup_at + timedelta(hours=1)
        with patch("django.utils.timezone.now", return_value=early_return):
            self.assertEqual(self.client.post(first + "return/").status_code, 201)
            self.assertEqual(CapacityDemand.objects.get(active=True).quantity, 1)
            self.assertEqual(capacity(next_day, 2), ("unavailable", 1))
            damaged = self.client.post(first + "inspect/", {
                "result": "damaged", "condition": "Cracked case", "accessories": ["Case"],
            }, format="json")
            self.assertEqual(damaged.status_code, 201, damaged.data)
            self.assertEqual(capacity(next_day, 2), ("unavailable", 0))
            cleared = self.client.post(first + "inspect/", {
                "result": "clear", "condition": "Good", "accessories": ["Case"],
                "supersedes": damaged.data["id"], "correction_reason": "Rechecked condition",
            }, format="json")
            self.assertEqual(cleared.status_code, 201, cleared.data)
            self.assertEqual(capacity(next_day, 2), ("unavailable", 1))

        with patch("django.utils.timezone.now", return_value=revision.due_at):
            self.assertEqual(self.client.post(second + "return/").status_code, 201)
            self.assertFalse(CapacityDemand.objects.filter(active=True).exists())
            clear = self.client.post(second + "inspect/", {
                "result": "clear", "condition": "Good", "accessories": ["Case"],
            }, format="json")
            self.assertEqual(clear.status_code, 201, clear.data)
            self.assertEqual(capacity(next_day, 2), ("unavailable", 1))
            self.assertEqual(capacity(later_day, 2), ("available", 2))

    def test_staff_lists_calendar_and_role_boundaries(self):
        revision = self.book()
        day = next_rental_day().isoformat()
        calendar = f"/api/v1/staff/calendar/?start_date={day}&end_date={day}"
        for actor in (self.owner, self.other, self.finance, self.support):
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get(calendar).status_code, 403)
        self.client.force_authenticate(self.ops)
        with self.assertNumQueries(4):
            reply = self.client.get(calendar)
        self.assertEqual(reply.status_code, 200, reply.data)
        self.assertEqual(reply.data["results"][0]["booking_id"], str(revision.booking_id))
        self.assertEqual(self.client.get("/api/v1/staff/today/").status_code, 200)
        self.assertEqual(
            self.client.post("/api/v1/staff/emergency-closures/", {}, format="json").status_code,
            403,
        )
        prepared = self.prepare(revision, [self.a])
        self.assertEqual(prepared.status_code, 200, prepared.data)
        with self.assertNumQueries(6):
            detail = self.client.get(self.staff_path(revision))
        self.assertEqual(detail.data["items"][0]["model"], self.model.slug)

    def test_late_customer_does_not_stop_another_confirmed_pickup(self):
        spare = Unit.objects.create(model=self.model, asset_no="C")
        self.other.first_name = "Waiting"
        self.other.save(update_fields=["first_name"])
        for customer in (self.owner, self.other):
            fund_wallet(customer, self.finance, 9000)
        late = self.book()
        # Overlaps both rentals, and so connects them in the capacity check.
        self.book(end=next_rental_day(8))
        self.handed_over(late, [self.a])
        Allocation.objects.update(due_at=timezone.now() - timedelta(minutes=5))
        waiting = self.book(owner=self.other, end=next_rental_day(5))
        self.assertEqual(self.prepare(waiting, [self.a]).data["code"], "allocation_conflict")
        prepared = self.prepare(waiting, [spare])
        self.assertEqual(prepared.status_code, 200, prepared.data)
        with patch("apps.rentals.pickup.timezone.now", return_value=waiting.pickup_at):
            code = self.code(waiting, prepared.data["prepared_at"], actor=self.other)
            result = self.handover(waiting, code.data["code"])
        self.assertEqual(result.status_code, 200, result.data)

    def publish_calendar(self, **changes):
        version = OperatingVersion.objects.create(
            created_by=self.manager,
            configuration={
                **self.version.configuration, "calendar": {**DEMO_CALENDAR, **changes},
            },
            commercial_enabled=True,
            policy_approved=True,
            policy=self.version.policy,
        )
        OperatingState.objects.update(active_version=version)

    def test_staff_day_is_a_local_day_even_after_opening_hours_change(self):
        revision = self.book(end=next_rental_day(8))
        day = next_rental_day()
        self.publish_calendar(opens="10:00", pickup_start="10:00")
        self.client.force_authenticate(self.ops)

        def today(now):
            with patch("apps.rentals.operation_views.timezone.now", return_value=now):
                return self.client.get("/api/v1/staff/today/").data["count"]

        self.assertEqual(today(revision.pickup_at + timedelta(minutes=5)), 1)
        self.assertEqual(today(revision.pickup_at - timedelta(hours=20)), 0)
        for shift, expected in ((-1, 0), (0, 1)):
            query = (day + timedelta(days=shift)).isoformat()
            reply = self.client.get(
                f"/api/v1/staff/calendar/?start_date={query}&end_date={query}"
            )
            self.assertEqual(reply.data["count"], expected)

    def test_extension_is_refused_on_a_holiday_added_after_booking(self):
        revision = self.book()
        self.handed_over(revision, [self.a])
        holiday = self.calendar.next_workday(next_rental_day())
        self.publish_calendar(holidays=[holiday.isoformat()])
        self.client.force_authenticate(self.owner)

        def extend(day):
            return self.client.post(
                self.owner_path(revision) + "preview/",
                {"revision": 1, "action": "extend", "end_date": day.isoformat()},
                format="json",
            )

        refused = extend(holiday)
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertIn("end_date", refused.data)
        self.assertEqual(extend(self.calendar.next_workday(holiday)).status_code, 200)

    def test_inspection_deadline_skips_a_holiday_added_after_booking(self):
        revision = self.book()
        allocation = self.handed_over(revision, [self.a]).data["allocations"][0]["id"]
        holiday = self.calendar.next_workday(next_rental_day())
        self.publish_calendar(holidays=[holiday.isoformat()])
        with patch("django.utils.timezone.now", return_value=revision.due_at):
            self.client.post(self.staff_path(revision) + f"units/{allocation}/return/")
        self.assertEqual(
            ReturnRecord.objects.get().inspect_by.astimezone(self.calendar.zone).date(),
            self.calendar.next_workday(holiday),
        )

    def test_emergency_pickup_overlap_suspends_no_show(self):
        revision = self.book()
        closure_actor = account("closure-operations", "operations.emergency_close")
        self.client.force_authenticate(closure_actor)
        response = self.client.post(
            "/api/v1/staff/emergency-closures/",
            {
                "starts_at": (revision.pickup_at + timedelta(minutes=30)).isoformat(),
                "ends_at": (revision.pickup_at + timedelta(hours=1)).isoformat(),
                "reason": "Temporary closure",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 201, response.data)
        with (
            patch("apps.rentals.changes.timezone.now", return_value=revision.booking.no_show_at),
            patch("apps.rentals.tasks.close_booking_no_show.delay") as queue,
        ):
            self.assertFalse(mark_no_show(revision.booking_id, revision.sequence))
            scan_booking_no_shows()
            queue.assert_not_called()
        revision.booking.refresh_from_db()
        self.assertEqual(revision.booking.state, Booking.State.CONFIRMED)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.refundable_rent_minor, revision.rent_minor)
        self.client.force_authenticate(self.ops)
        response = self.client.get("/api/v1/staff/today/")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["results"][0]["at_risk"])

    def test_risk_query_sees_new_pickup_and_return_closures_without_extra_reads(self):
        from .operation_views import scheduled_bookings

        revision = self.book()
        queryset = scheduled_bookings(timezone.now()).filter(pk=revision.booking_id)
        with self.assertNumQueries(1):
            self.assertFalse(queryset.get().at_risk)
        for instant in (revision.pickup_at, revision.due_at):
            closure = EmergencyClosure.objects.create(
                actor=self.ops,
                reason="Synthetic emergency closure",
                period=DateTimeTZRange(instant, instant + timedelta(minutes=1), "[)"),
            )
            with self.assertNumQueries(1):
                self.assertTrue(queryset.get().at_risk)
            closure.delete()
            with self.assertNumQueries(1):
                self.assertFalse(queryset.get().at_risk)

    def test_late_return_keeps_only_affected_deposit_for_review(self):
        revision = self.book(quantity=2)
        handed = self.handed_over(revision, [self.a, self.b])
        for first, last in ((0, 40), (30, 60)):
            EmergencyClosure.objects.create(
                actor=self.ops,
                reason="Temporary closure",
                period=DateTimeTZRange(
                    revision.due_at + timedelta(minutes=first),
                    revision.due_at + timedelta(minutes=last),
                ),
            )
        for allocation, minutes in zip(handed.data["allocations"], (120, 121), strict=True):
            url = self.staff_path(revision) + f"units/{allocation['id']}/"
            with patch(
                "apps.rentals.returns.timezone.now",
                return_value=revision.due_at + timedelta(minutes=minutes),
            ):
                self.assertEqual(self.client.post(url + "return/").status_code, 201)
                inspected = self.client.post(
                    url + "inspect/",
                    {"result": "clear", "accessories": ["Case"], "condition": "Good"},
                    format="json",
                )
                self.assertEqual(inspected.status_code, 201, inspected.data)
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_minor, 900)
        issue = OperationalIssue.objects.get(kind=OperationalIssue.Kind.LATE_REVIEW)
        self.assertEqual(issue.allocation_id, handed.data["allocations"][1]["id"])
        self.assertFalse(self.wallet.entries.filter(kind=LedgerEntry.Kind.RENT_REFUND).exists())

    def test_inspection_photo_bound_to_booking_and_current_scope(self):
        revision = self.book()
        self.client.force_authenticate(self.ops)
        buffer = BytesIO()
        Image.new("RGB", (5, 5), "white").save(buffer, format="PNG")
        with TemporaryDirectory() as folder, override_settings(PRIVATE_MEDIA_ROOT=folder):
            with (
                patch("apps.files.tasks.enqueue_file"),
                self.captureOnCommitCallbacks(execute=True),
            ):
                response = self.client.post(
                    "/api/v1/files/",
                    {
                        "purpose": "inspection_photo",
                        "booking_id": str(revision.booking_id),
                        "file": SimpleUploadedFile("condition.png", buffer.getvalue(), "image/png"),
                    },
                    format="multipart",
                )
            self.assertEqual(response.status_code, 202, response.data)
            item = FileObject.objects.get(public_id=response.data["id"])
            process_file(item.pk)
            response = self.prepare(revision, [self.a], photos=[str(item.public_id)])
            self.assertEqual(response.status_code, 200, response.data)
            reference_url = f"/api/v1/files/{item.public_id}/inspection-reference/"
            reference = self.client.get(reference_url)
            self.assertEqual(reference.status_code, 200, reference.data)
            StaffAccess.objects.filter(user=self.ops).update(grants=[])
            revoked = self.client.get(
                reference.data["url"],
                HTTP_X_FILE_REFERENCE=reference.data["download_reference"],
            )
            self.assertEqual(revoked.status_code, 404)
            self.client.force_authenticate(self.other)
            self.assertEqual(self.client.get(reference_url).status_code, 404)
            self.client.force_authenticate(self.owner)
            own = self.client.get(reference_url)
            download = self.client.get(
                own.data["url"],
                HTTP_X_FILE_REFERENCE=own.data["download_reference"],
            )
            self.assertEqual(download.status_code, 200)
            self.assertEqual(download["Cache-Control"], "private, no-store")
            self.assertTrue(b"".join(download.streaming_content))
            self.assertFalse(cleanup_file(item.pk))


class OperationRaceTests(TransactionTestCase):
    def setUp(self):
        self.owner = customer_fixture("operations-race-owner")
        self.owner.first_name, self.owner.last_name = "Rental", "Customer"
        self.owner.save(update_fields=["first_name", "last_name"])
        self.other = customer_fixture("operations-race-other")
        self.ops = account("operations-race-ops", "operations")
        finance = account("operations-race-finance", "finance")
        manager = account("operations-race-settings", "settings.manage")
        version = set_booking_gate(manager, True)
        self.calendar = RentalCalendar.from_configuration(version.configuration)
        self.model = make_model()
        self.a = Unit.objects.create(model=self.model, asset_no="race-a")
        self.wallet = fund_wallet(self.owner, finance, 1200)
        fund_wallet(self.other, finance, 3000)
        self.day = next_rental_day()
        self.initial, _ = self.confirm(self.owner, self.quote(self.owner), "race-booking")
        self.slot = self.initial.lines.get().pricesegment_set.get().slot_id

    def quote(self, actor, start=None, end=None):
        start = start or self.day
        return create_phone_quote(
            self.ops,
            actor.pk,
            start,
            end or start,
            [{"model": self.model.slug, "quantity": 1}],
            {"kind": "personal"},
        )

    def confirm(self, actor, quote, key):
        return confirm_booking(actor, quote.public_id, quote.revision, key)

    def prepare(self, unit):
        return prepare_booking(
            self.ops,
            self.initial.booking_id,
            1,
            {self.slot: {"unit_id": unit.pk, "condition": "Ready"}},
        )

    def credential(self):
        prepared = self.prepare(self.a)
        return issue_pickup_code(
            self.owner,
            self.initial.booking_id,
            1,
            prepared.prepared_at,
            True,
        )

    def collect(self, credential):
        return handover_booking(
            self.ops,
            self.initial.booking_id,
            1,
            credential["code"],
            "Rental Customer",
            False,
        )

    def race(self, first, second):
        entered = Event()

        def contender():
            try:
                entered.set()
                return second()
            except BookingConflict as error:
                return error.default_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                first()
                future = pool.submit(contender)
                self.assertTrue(entered.wait(5))
                self.assertFalse(future.done())
            return future.result(timeout=5)

    def test_handover_wins_against_waiting_customer_cancellation(self):
        initial = self.initial
        preview = preview_change(self.owner, initial.booking_id, 1, BookingChange.Kind.CANCEL, {})
        with patch("apps.rentals.pickup.timezone.now", return_value=initial.pickup_at):
            credential = self.credential()
            result = self.race(
                lambda: self.collect(credential),
                lambda: commit_change(self.owner, initial.booking_id, preview.pk, "cancel-race"),
            )
        self.assertEqual(result, "booking_state_conflict")
        self.wallet.refresh_from_db()
        self.assertEqual(
            (
                self.wallet.available_minor,
                self.wallet.held_minor,
                self.wallet.refundable_rent_minor,
            ),
            (100, 900, 0),
        )
        self.assertFalse(self.wallet.entries.filter(kind=LedgerEntry.Kind.RENT_REFUND).exists())

    def test_handover_before_closing_beats_waiting_no_show(self):
        initial = self.initial
        with patch("apps.rentals.pickup.timezone.now", return_value=initial.pickup_at):
            credential = self.credential()
        with patch("apps.rentals.pickup.timezone.now", return_value=initial.booking.no_show_at):

            def before_closing():
                with patch("apps.rentals.pickup.timezone.now", return_value=initial.pickup_at):
                    self.collect(credential)

            result = self.race(before_closing, lambda: mark_no_show(initial.booking_id, 1))
        self.assertFalse(result)
        initial.booking.refresh_from_db()
        self.assertEqual(initial.booking.state, Booking.State.HANDED_OVER)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.held_minor, self.wallet.refundable_rent_minor), (900, 0))

    def test_maintenance_wins_against_waiting_swap(self):
        from .services import create_block

        other = Unit.objects.create(model=self.model, asset_no="race-b")
        self.prepare(self.a)
        demand = CapacityDemand.objects.get(booking_id=self.initial.booking_id)
        result = self.race(
            lambda: create_block(
                self.ops,
                other.pk,
                demand.period.lower,
                demand.period.upper,
                UnitBlock.Kind.MAINTENANCE,
                "Conflict",
            ),
            lambda: self.prepare(other),
        )
        self.assertEqual(result, "allocation_conflict")
        self.assertEqual(Allocation.objects.get(active=True).unit_id, self.a.pk)

    def test_confirmation_wins_against_waiting_swap(self):
        other = Unit.objects.create(model=self.model, asset_no="race-b")
        self.prepare(other)
        demand = CapacityDemand.objects.get(booking_id=self.initial.booking_id)
        UnitBlock.objects.create(
            unit=other,
            kind=UnitBlock.Kind.MAINTENANCE,
            period=DateTimeTZRange(
                demand.period.upper + timedelta(minutes=1),
                demand.period.upper + timedelta(hours=1),
            ),
        )
        quote = self.quote(self.other, end=self.calendar.next_workday(self.day))
        result = self.race(
            lambda: self.confirm(self.other, quote, "confirm-vs-swap"),
            lambda: self.prepare(self.a),
        )
        self.assertEqual(result, "allocation_conflict")
        self.assertEqual(Allocation.objects.get(active=True).unit_id, other.pk)
        self.assertTrue(Booking.objects.filter(customer=self.other).exists())

    def test_confirmation_wins_against_waiting_extension(self):
        initial = self.initial
        later = self.calendar.next_workday(self.day)
        with patch("apps.rentals.pickup.timezone.now", return_value=initial.pickup_at):
            self.collect(self.credential())
        # The original occupancy ends at this pickup, so the new quote is valid.
        quote = self.quote(self.other, start=later)
        finance = account("additional-race-finance", "finance")
        fund_wallet(self.owner, finance, 1500)
        preview = preview_change(
            self.owner,
            initial.booking_id,
            1,
            BookingChange.Kind.EXTEND,
            {"end_date": str(later)},
        )
        self.wallet.refresh_from_db()
        balance = self.wallet.available_minor
        result = self.race(
            lambda: self.confirm(self.other, quote, "confirm-vs-extension"),
            lambda: commit_change(self.owner, initial.booking_id, preview.pk, "extension-race"),
        )
        self.assertEqual(result, "capacity_unavailable")
        self.wallet.refresh_from_db()
        initial.booking.refresh_from_db()
        self.assertEqual(initial.booking.current_revision_id, initial.pk)
        self.assertEqual(self.wallet.available_minor, balance)
        allocation = Allocation.objects.get(demand__booking_id=initial.booking_id)
        self.assertEqual(allocation.due_at, initial.due_at)
