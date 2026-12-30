"""The last unit under two simultaneous requests, including a late or crowded schedule."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from threading import Barrier
from uuid import uuid4

from django.db import connections
from django.test import TransactionTestCase
from django.utils import timezone
from rest_framework.exceptions import APIException

from apps.wallet.ledger import reconcile_wallet
from apps.wallet.models import Wallet
from apps.wallet.test_fixtures import account

from .booking import confirm_booking
from .booking_fixtures import customer_fixture, fund_wallet, next_rental_day, set_booking_gate
from .changes import commit_change, preview_change
from .models import Allocation, Booking, CapacityDemand, Revision, Unit
from .operations import prepare_booking
from .quotes import create_phone_quote
from .test_capacity import crowded_periods, make_demand, make_model


class LastUnitRaceTests(TransactionTestCase):
    def setUp(self):
        self.ops = account("last-operations", "operations")
        self.finance = account("last-finance", "finance")
        manager = account("last-manager", "settings.manage")
        set_booking_gate(manager, True)
        self.item = make_model()
        self.units = [Unit.objects.create(model=self.item, asset_no="last-1")]
        self.day = next_rental_day()

    def customer(self, name):
        customer = customer_fixture(f"last-{name}")
        fund_wallet(customer, self.finance, 50000)
        return customer

    def add_unit(self):
        self.units.append(
            Unit.objects.create(model=self.item, asset_no=f"last-{len(self.units) + 1}")
        )

    def quote(self, customer, start=None, end=None, quantity=1):
        start = start or self.day
        return create_phone_quote(
            self.ops, customer.pk, start, end or start,
            [{"model": self.item.slug, "quantity": quantity}], {"kind": "personal"},
        )

    def confirm(self, customer, quote):
        return confirm_booking(customer, quote.public_id, quote.revision, uuid4().hex)[0]

    def book(self, name, *dates):
        customer = self.customer(name)
        return self.confirm(customer, self.quote(customer, *dates))

    def add_one(self, revision):
        """Review one more unit now, and return the confirmation to race later."""
        owner = revision.booking.customer
        line = revision.lines.get()
        preview = preview_change(
            owner, revision.booking_id, 1, "amend",
            {"quantities": {str(line.line_key): line.quantity + 1}},
        )
        return lambda: commit_change(owner, revision.booking_id, preview.pk, uuid4().hex)

    def race(self, *actions):
        start = Barrier(len(actions), timeout=8)

        def attempt(action):
            try:
                start.wait()
                action()
                return "done"
            except APIException as error:
                return error.default_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            return sorted(f.result(timeout=15) for f in [pool.submit(attempt, a) for a in actions])

    def assert_one_winner(self, *actions, usable):
        before = self.agreements()
        self.assertEqual(self.race(*actions), ["capacity_unavailable", "done"])
        demands = CapacityDemand.objects.filter(active=True).exclude(
            allocation__handed_over_at__isnull=False
        ).values_list("period", "quantity")
        for period, _ in demands:
            # A count can only peak where one of the periods begins.
            busy = sum(q for other, q in demands if other.lower <= period.lower < other.upper)
            self.assertLessEqual(busy, usable)
        after = self.agreements()
        self.assertEqual({key: after[key] for key in before}, before)
        for wallet in Wallet.objects.all():
            reconcile_wallet(wallet.pk)

    def agreements(self):
        return {
            row["pk"]: row
            for row in Revision.objects.values(
                "pk", "pickup_at", "due_at", "rent_minor", "deposit_minor", "agreement"
            )
        }

    def make_late(self, revision, unit):
        slot = revision.lines.get().pricesegment_set.get().slot_id
        prepare_booking(self.ops, revision.booking_id, 1, {
            slot: {"unit_id": unit.pk, "condition": "Ready", "accessories": []},
        })
        # Capacity uses the PostgreSQL clock, so the deadline moves instead of the clock.
        Allocation.objects.filter(demand__booking=revision.booking).update(
            handed_over_at=timezone.now() - timedelta(hours=3),
            due_at=timezone.now() - timedelta(hours=1),
        )
        Booking.objects.filter(pk=revision.booking_id).update(state=Booking.State.HANDED_OVER)

    def test_confirmation_and_added_quantity_share_one_last_unit(self):
        self.add_unit()
        booked = self.book("holder")
        rival = self.customer("rival")
        quote = self.quote(rival)
        self.assert_one_winner(
            self.add_one(booked), lambda: self.confirm(rival, quote), usable=2
        )

    def test_two_added_quantities_share_one_last_unit(self):
        self.add_unit()
        self.add_unit()
        first, second = self.book("first"), self.book("second")
        self.assert_one_winner(self.add_one(first), self.add_one(second), usable=3)

    def test_late_unit_leaves_exactly_the_other_unit_to_book(self):
        self.add_unit()
        self.make_late(self.book("late"), self.units[0])
        first, second = self.customer("first"), self.customer("second")
        a, b = self.quote(first), self.quote(second)
        self.assert_one_winner(
            lambda: self.confirm(first, a), lambda: self.confirm(second, b), usable=1
        )

    def test_last_place_in_a_crowded_schedule_is_sold_once(self):
        while len(self.units) < 6:
            self.add_unit()
        first, second = self.customer("first"), self.customer("second")
        a, b = self.quote(first), self.quote(second)
        opening = datetime.fromisoformat(a.agreement["pickup_starts_at"])
        closing = datetime.fromisoformat(a.agreement["items"][0]["occupancy_ends_at"])
        for window in crowded_periods(opening, closing, units=6):
            make_demand(self.item, window)
        self.assert_one_winner(
            lambda: self.confirm(first, a), lambda: self.confirm(second, b), usable=6
        )
