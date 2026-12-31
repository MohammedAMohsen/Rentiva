import re
from importlib import import_module
from unittest.mock import patch

from django.apps import apps
from django.core.cache import cache
from django.test import override_settings
from django.utils import translation
from rest_framework.test import APITestCase

from apps.notifications.documents import customer_document
from apps.notifications.models import Event
from apps.notifications.staff_documents import staff_document
from apps.support.services import create_conversation
from apps.wallet.test_fixtures import account

from .booking_fixtures import (
    book,
    customer_fixture,
    fund_wallet,
    next_rental_day,
    set_booking_gate,
)
from .models import Booking, Unit, new_booking_number
from .test_capacity import make_model

NUMBER = re.compile(r"RN-[1-9][0-9]{5}")


@override_settings(DEMO_MODE=True)
class BookingNumberTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("number-owner")
        cls.other = customer_fixture("number-other")
        cls.ops = account("number-ops", "operations")
        finance = account("number-finance", "finance")
        set_booking_gate(account("number-manager", "settings.manage"), True)
        cls.model = make_model("number-camera")
        Unit.objects.create(model=cls.model, asset_no="number-a")
        Unit.objects.create(model=cls.model, asset_no="number-b")
        fund_wallet(cls.owner, finance, 10000)
        cls.revision = book(cls.owner, cls.ops, cls.model, next_rental_day())
        cls.booking = cls.revision.booking
        cls.number = cls.booking.number

    def setUp(self):
        cache.clear()

    def test_the_customer_and_the_team_read_the_same_number(self):
        self.assertRegex(self.number, NUMBER)
        self.client.force_authenticate(self.owner)
        path = f"/api/v1/bookings/{self.booking.pk}/"
        self.assertEqual(self.client.get(path).data["booking_number"], self.number)
        self.assertEqual(self.client.get(path + "operations/").data["booking_number"], self.number)
        for url in ("/api/v1/bookings/", "/api/v1/dashboard/"):
            data = self.client.get(url).data
            rows = data.get("results") or data["bookings"]
            self.assertEqual(rows[0]["booking_number"], self.number)
        talk = create_conversation(self.owner, booking_id=self.booking.pk)
        row = self.client.get(f"/api/v1/conversations/{talk.pk}/").data
        self.assertEqual(row["booking_number"], self.number)
        self.client.force_authenticate(self.ops)
        path = f"/api/v1/staff/bookings/{self.booking.pk}/"
        self.assertEqual(self.client.get(path).data["booking_number"], self.number)

    def test_the_team_finds_it_as_the_customer_says_it(self):
        Booking.objects.filter(pk=self.booking.pk).update(number="RN-482731")
        book(self.owner, self.ops, self.model, next_rental_day())
        self.client.force_authenticate(self.ops)
        for said in ("RN-482731", "rn 482731", "482731", " rn482731 ", "٤٨٢٧٣١", "#RN-482731",
                     "RN\u2011482731", "RN–482731", "\u200fRN-482731", "482 731"):
            data = self.client.get("/api/v1/staff/bookings/", {"number": said}).data
            self.assertEqual([row["booking_number"] for row in data["results"]], ["RN-482731"])
        data = self.client.get("/api/v1/staff/bookings/", {"number": "RN-000001"}).data
        self.assertEqual(data["count"], 0)
        for wrong in ("48273", "4827311", "RN-48273x"):
            answer = self.client.get("/api/v1/staff/bookings/", {"number": wrong})
            self.assertEqual(answer.status_code, 400, wrong)
        self.assertEqual(self.client.get("/api/v1/staff/bookings/").data["count"], 2)
        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get("/api/v1/staff/bookings/").status_code, 403)

    def test_a_number_never_opens_another_customers_booking(self):
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/v1/bookings/{self.number}/").status_code, 404)
        self.assertEqual(self.client.get("/api/v1/bookings/").data["count"], 0)

    def test_a_taken_number_is_not_given_again(self):
        taken = int(self.number[3:]) - 100_000
        free = (taken + 1) % 900_000
        with patch("apps.rentals.models.randbelow", side_effect=[taken, free]):
            self.assertEqual(new_booking_number(), f"RN-{100_000 + free}")

    def test_messages_name_the_booking_in_both_languages(self):
        event = Event.objects.get(kind="booking.confirmed")
        staff = Event.objects.get(kind="staff.booking_confirmed")
        for language, label in (("ar", "رقم الحجز"), ("en", "Booking number")):
            with translation.override(language):
                self.assertEqual(customer_document(event).rows[0], (label, self.number))
                self.assertIn(self.number, staff_document(staff).summary)
        # Events saved before the number existed still read well.
        for old in (event, staff):
            old.facts.pop("booking_number")
        self.assertNotIn("Booking number", dict(customer_document(event).rows))
        self.assertTrue(staff_document(staff).summary)

    def test_the_migration_numbers_older_bookings(self):
        book(self.owner, self.ops, self.model, next_rental_day())
        import_module("apps.rentals.migrations.0009_booking_number").number_bookings(apps, None)
        numbers = list(Booking.objects.values_list("number", flat=True))
        self.assertEqual(len(set(numbers)), 2)
        self.assertTrue(all(NUMBER.fullmatch(number) for number in numbers))
