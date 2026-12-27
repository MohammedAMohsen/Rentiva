from datetime import UTC, date, datetime
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from rest_framework.test import APIClient, APITestCase

from apps.wallet.ledger import reconcile_wallet
from apps.wallet.models import Wallet
from apps.wallet.test_fixtures import account

from .booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from .models import Booking, CapacityDemand, Unit
from .test_capacity import make_model

API = "/api/v1"
DAY_27 = "2026-12-27"
DAY_28 = "2026-12-28"
DAY_29 = "2026-12-29"
DAY_30 = "2026-12-30"


class AvailabilityFlowTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        manager = account("availability-settings", "settings.manage")
        cls.finance = account("availability-finance", "finance")
        set_booking_gate(manager, True)
        cls.model = make_model()
        Unit.objects.bulk_create(
            [Unit(model=cls.model, asset_no=f"camera-{number}") for number in range(1, 11)]
        )
        cls.customers = [customer_fixture(f"availability-customer-{n}") for n in (1, 2, 3)]

    def setUp(self):
        self.enterContext(
            patch("django.utils.timezone.now", return_value=datetime(2026, 12, 26, 10, tzinfo=UTC))
        )
        cache.clear()
        self.clients = []
        for customer in self.customers:
            fund_wallet(customer, self.finance, 20000)
            client = APIClient()
            client.force_authenticate(customer)
            self.clients.append(client)

    def check_capacity(self, start, end, quantity, expected):
        result = self.client.get(
            f"{API}/catalog/{self.model.slug}/",
            {"start_date": start, "end_date": end, "quantity": quantity},
        )
        self.assertEqual(result.status_code, 200, result.data)
        status = "available" if quantity == expected else "unavailable"
        self.assertEqual((result.data["availability"], result.data["verified_quantity"]),
                         (status, expected))

    def quote(self, client, start, end, quantity):
        current = client.get(f"{API}/cart/").data
        cart = client.patch(
            f"{API}/cart/", {
                "revision": current["revision"],
                "start_date": start, "end_date": end,
                "lines": [{"model": self.model.slug, "quantity": quantity}],
            }, format="json",
        )
        self.assertEqual(cart.status_code, 200, cart.data)
        response = client.post(
            f"{API}/cart/quote/",
            {"revision": cart.data["revision"], "agreement": {"kind": "personal"}},
            format="json",
        )
        self.assertIn(response.status_code, (200, 201), response.data)
        return response.data

    def confirm(self, client, quote):
        return client.post(
            f"{API}/bookings/", {"quote_id": quote["quote_id"], "revision": quote["revision"]},
            format="json", HTTP_IDEMPOTENCY_KEY=uuid4().hex,
        )

    def change(self, client, booking, action, **values):
        resource = f"{API}/bookings/{booking['booking_id']}"
        review = client.post(
            f"{resource}/preview/", {"action": action, "revision": booking["revision"], **values},
            format="json",
        )
        self.assertEqual(review.status_code, 200, review.data)
        result = client.post(
            f"{resource}/changes/", {"preview_id": review.data["preview_id"]},
            format="json", HTTP_IDEMPOTENCY_KEY=uuid4().hex,
        )
        self.assertEqual(result.status_code, 201, result.data)
        return result.data

    def test_ten_cameras_overlap_exhaustion_and_stale_quote(self):
        first, second, third = self.clients
        first_quote = self.quote(first, DAY_27, DAY_29, 5)
        second_quote = self.quote(second, DAY_27, DAY_29, 5)
        third_quote = self.quote(third, DAY_28, DAY_29, 3)
        self.assertFalse(CapacityDemand.objects.exists())
        self.check_capacity(DAY_27, DAY_29, 10, 10)

        confirmed = self.confirm(first, first_quote)
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.assertEqual(confirmed.data["rent_minor"], "3000")  # 5 × 3 × 200
        self.check_capacity(DAY_27, DAY_29, 6, 5)
        self.check_capacity(DAY_28, DAY_29, 5, 5)
        confirmed = self.confirm(second, second_quote)
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.check_capacity(DAY_28, DAY_29, 3, 0)
        self.check_capacity(DAY_29, DAY_29, 3, 0)
        self.check_capacity(DAY_30, DAY_30, 10, 10)

        refused = self.confirm(third, third_quote)
        self.assertEqual(refused.status_code, 409, refused.data)
        self.assertEqual(refused.data["code"], "capacity_unavailable")
        self.assertEqual(refused.data["preview"]["items"][0]["verified_model_quantity"], 0)
        self.assertEqual(Booking.objects.count(), 2)
        wallet = Wallet.objects.get(owner=self.customers[2])
        self.assertEqual((wallet.available_minor, wallet.held_minor), (20000, 0))
        reconcile_wallet(wallet.pk)

    def test_confirmed_reduction_cancellation_and_new_booking_use_released_units(self):
        first, second, third = self.clients
        booking = self.confirm(first, self.quote(first, DAY_27, DAY_29, 5)).data
        other = self.confirm(second, self.quote(second, DAY_27, DAY_29, 5)).data
        line_key = booking["lines"][0]["line_key"]
        lower = self.change(
            first, booking, "amend", quantities=[{"line_key": line_key, "quantity": 2}],
        )
        self.assertEqual(lower["agreement"]["items"][0]["quantity"], 2)
        self.check_capacity(DAY_28, DAY_29, 4, 3)
        confirmed = self.confirm(third, self.quote(third, DAY_28, DAY_29, 3))
        self.assertEqual(confirmed.status_code, 201, confirmed.data)
        self.check_capacity(DAY_28, DAY_29, 1, 0)
        self.check_capacity(DAY_27, DAY_27, 4, 3)

        cancelled = self.change(second, other, "cancel")
        self.assertEqual(cancelled["state"], "cancelled")
        self.check_capacity(DAY_28, DAY_29, 6, 5)
        self.check_capacity(DAY_27, DAY_27, 9, 8)

    def test_date_move_and_shortening_only_release_the_confirmed_difference(self):
        first, second, _ = self.clients
        booked = self.confirm(first, self.quote(first, DAY_27, DAY_29, 10))
        self.assertEqual(booked.status_code, 201, booked.data)
        other = self.confirm(second, self.quote(second, DAY_30, DAY_30, 10))
        self.assertEqual(other.status_code, 201, other.data)
        booking = booked.data
        blocked = first.post(
            f"{API}/bookings/{booking['booking_id']}/preview/",
            {"action": "amend", "revision": 1, "start_date": DAY_28, "end_date": DAY_30},
            format="json",
        )
        self.assertEqual(blocked.status_code, 409, blocked.data)
        self.assertEqual(blocked.data["code"], "capacity_unavailable")
        self.check_capacity(DAY_27, DAY_27, 1, 0)

        moved = self.change(first, booking, "amend", start_date=DAY_28, end_date=DAY_29)
        self.check_capacity(DAY_27, DAY_27, 10, 10)
        self.check_capacity(DAY_29, DAY_29, 1, 0)
        self.change(first, moved, "amend", end_date=DAY_28)
        self.check_capacity(DAY_28, DAY_28, 1, 0)
        self.check_capacity(DAY_29, DAY_29, 10, 10)
        self.check_capacity(DAY_30, DAY_30, 1, 0)

    def test_turnaround_can_block_the_next_morning_and_cart_can_recheck(self):
        self.model.handling_minutes = 180
        self.model.save(update_fields=["handling_minutes"])
        first, second, _ = self.clients
        booked = self.confirm(first, self.quote(first, DAY_27, DAY_29, 10))
        self.assertEqual(booked.status_code, 201, booked.data)
        self.check_capacity(DAY_30, DAY_30, 3, 0)
        demand = CapacityDemand.objects.get(active=True)
        calendar = booked.data["agreement"]
        self.assertEqual(calendar["end_date"], DAY_29)
        self.assertGreater(demand.period.upper.date(), date.fromisoformat(DAY_30))
        current = second.get(f"{API}/cart/").data
        refused = second.patch(
            f"{API}/cart/", {
                "revision": current["revision"], "start_date": DAY_30, "end_date": DAY_30,
                "lines": [{"model": self.model.slug, "quantity": 3}],
            }, format="json",
        )
        self.assertEqual(refused.status_code, 400, refused.data)
        self.assertEqual(refused.data["code"], "cart_quantity_unavailable")
        self.check_capacity("2026-12-31", "2026-12-31", 10, 10)
