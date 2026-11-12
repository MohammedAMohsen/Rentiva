from concurrent.futures import ThreadPoolExecutor
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from django.db import connection, connections, transaction
from django.test import TransactionTestCase

from apps.rentals.booking import BookingConflict
from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from apps.rentals.models import Unit
from apps.rentals.test_capacity import make_model

from .ledger import reconcile_wallet
from .models import LedgerEntry, SettlementDecision
from .settlement_fixtures import inspected_booking
from .settlements import decide_settlement, publish_settlement
from .test_fixtures import account


class SettlementConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = customer_fixture("settlement-race-owner")
        self.owner.first_name, self.owner.last_name = "Rental", "Customer"
        self.owner.save()
        self.finance = account("settlement-race-finance", "finance")
        ops = account("settlement-race-ops", "operations")
        set_booking_gate(self.finance, True)
        model = make_model("settlement-race")
        model.prices.all().update(daily_minor=20, deposit_minor=100)
        unit = Unit.objects.create(model=model, asset_no="settlement-race")
        self.wallet = fund_wallet(self.owner, self.finance, 120)
        self.booking, self.allocation, _ = inspected_booking(self.owner, ops, model, unit)
        self.first = self.publish(0, 30)

    def publish(self, expected, amount):
        return publish_settlement(
            self.finance,
            uuid4().hex,
            booking_id=self.booking.booking_id,
            allocation_id=self.allocation.pk,
            expected_revision=expected,
            reason="New cost assessment",
            lines=[{"kind": "damaged", "amount_minor": amount, "rationale": "Repair estimate"}],
        )

    def decide(self, key="race-decision"):
        return decide_settlement(
            self.finance,
            key,
            self.first.case_id,
            expected_revision=1,
            assessed_minor=30,
            rationale="Human decision",
            resolved_disputes=[],
        )

    def ordered_race(self, winner, waiting):
        from queue import Queue

        pids = Queue()

        def run_waiting():
            connections.close_all()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.put(cursor.fetchone()[0])
                try:
                    return waiting()
                except BookingConflict as error:
                    return error.default_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                result = winner()
                future = pool.submit(run_waiting)
                pid = pids.get(timeout=5)
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pid])
                        blocked = cursor.fetchone()[0]
                    if blocked:
                        break
                    sleep(0.01)
                self.assertTrue(blocked, "The second PostgreSQL connection did not wait on a lock.")
            return result, future.result(timeout=10)

    def test_new_revision_wins_against_stale_decision(self):
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=self.first.deadline_exclusive_at
        ):
            second, outcome = self.ordered_race(lambda: self.publish(1, 70), self.decide)
        self.assertEqual(outcome, "settlement_revision_conflict")
        self.assertFalse(SettlementDecision.objects.exists())
        self.assertEqual((second.held_minor, second.independent_minor), (30, 40))
        reconcile_wallet(self.wallet.pk)

    def test_decision_wins_and_revision_only_assesses_the_difference(self):
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=self.first.deadline_exclusive_at
        ):
            _, second = self.ordered_race(self.decide, lambda: self.publish(1, 70))
        self.assertEqual((second.held_minor, second.independent_minor), (0, 40))
        self.assertEqual(LedgerEntry.objects.filter(kind="settlement").count(), 1)
        reconcile_wallet(self.wallet.pk)

    def test_same_current_decision_key_commits_once(self):
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=self.first.deadline_exclusive_at
        ):
            winner, waiting = self.ordered_race(self.decide, self.decide)
        self.assertEqual(winner.pk, waiting.pk)
        self.assertEqual(LedgerEntry.objects.filter(kind="settlement").count(), 1)
        reconcile_wallet(self.wallet.pk)
