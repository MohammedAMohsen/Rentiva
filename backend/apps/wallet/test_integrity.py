"""A financial action happens once and completely, or leaves every table as it was."""

from concurrent.futures import ThreadPoolExecutor
from itertools import count
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from django.apps import apps
from django.db import close_old_connections, connection
from django.test import TestCase, TransactionTestCase, override_settings
from rest_framework.exceptions import APIException

from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from apps.rentals.models import Unit
from apps.rentals.test_capacity import make_model

from .ledger import reconcile_wallet
from .models import LedgerEntry, RefundRequest, TopUpRequest, Wallet
from .refund_fixtures import refund_source
from .refund_processing import match_refund_part, reject_refund_part, start_refund_part
from .refunds import preview_refund, request_refund
from .services import approve_topup, correct_topup, match_transfer, reject_topup, submit_topup
from .settlement_fixtures import inspected_booking
from .settlements import decide_settlement, dispute_settlement, publish_settlement
from .test_fixtures import account, match_values, set_operating, upload_proof


def private_files(test):
    folder = TemporaryDirectory()
    test.addCleanup(folder.cleanup)
    storage = override_settings(PRIVATE_MEDIA_ROOT=folder.name)
    storage.enable()
    test.addCleanup(storage.disable)


def matched_topup(owner, finance, reference, proof=None):
    proof = proof or upload_proof(owner)
    topup, _ = submit_topup(owner, proof.public_id, 12500, reference)
    match_transfer(finance, topup.public_id, **match_values(reference))
    return topup


def match_result(finance, part, outcome):
    return match_refund_part(
        finance,
        "match",
        part.pk,
        send_reference=part.attempt.send_reference,
        amount_minor=part.amount_minor,
        currency="USD",
        destination_id=part.attempt.destination_id,
        outcome=outcome,
        verification_reference="bank-row",
        reason="Bank statement checked",
    )


def snapshot():
    return {
        model.__name__: sorted(map(repr, model.objects.order_by().values_list()))
        for label in ("wallet", "notifications", "files")
        for model in apps.get_app_config(label).get_models()
    }


@override_settings(DEMO_MODE=True)
class InterruptedMoneyTests(TestCase):
    def setUp(self):
        private_files(self)
        self.owner = customer_fixture("interrupted-owner")
        self.owner.first_name, self.owner.last_name = "Rental", "Customer"
        self.owner.save()
        self.finance = account("interrupted-finance", "finance")

    def assert_whole_or_nothing(self, action):
        """Break the action at its first write, then its second, until it completes."""
        before = snapshot()
        for failing in count(1):
            writes = 0

            def interrupt(execute, sql, params, many, context, failing=failing):
                nonlocal writes
                if sql.startswith(("INSERT", "UPDATE", "DELETE")):
                    writes += 1
                    if writes == failing:
                        raise RuntimeError("Synthetic interruption")
                return execute(sql, params, many, context)

            try:
                with connection.execute_wrapper(interrupt):
                    action()
            except RuntimeError:
                self.assertEqual(snapshot(), before, failing)
            else:
                break
        self.assertGreater(failing, 5)
        self.assertNotEqual(snapshot(), before)
        reconcile_wallet(Wallet.objects.get(owner=self.owner).pk)

    def test_topup_approval_and_correction(self):
        set_operating(self.finance, True)
        with self.captureOnCommitCallbacks(execute=True):
            proof = upload_proof(self.owner)
        topup = matched_topup(self.owner, self.finance, "interrupted-1", proof)
        review = topup.reviews.first().public_id
        self.assert_whole_or_nothing(lambda: approve_topup(self.finance, topup.public_id, review))
        self.assert_whole_or_nothing(
            lambda: correct_topup(self.finance, topup.public_id, "Wrong transfer")
        )

    def test_refund_request_and_each_final_outcome(self):
        refund_source(self.owner, self.finance, 900, "interrupted")
        preview = preview_refund(self.owner, 300)["preview_id"]
        self.assert_whole_or_nothing(lambda: request_refund(self.owner, "request", preview))
        first = RefundRequest.objects.get().parts.get()
        start_refund_part(self.finance, "start", first.pk)
        first.refresh_from_db()
        self.assert_whole_or_nothing(lambda: match_result(self.finance, first, "complete"))
        preview = preview_refund(self.owner, 200)["preview_id"]
        refund, _ = request_refund(self.owner, "second", preview)
        part = refund.parts.get()
        self.assert_whole_or_nothing(
            lambda: reject_refund_part(self.finance, "reject", part.pk, "Not sent")
        )

    def test_claim_publication_dispute_and_decision(self):
        manager = account("interrupted-manager", "settings.manage")
        operations = account("interrupted-operations", "operations")
        set_booking_gate(manager, True)
        model = make_model("interrupted-camera")
        model.prices.all().update(daily_minor=20, deposit_minor=100)
        unit = Unit.objects.create(model=model, asset_no="interrupted-unit")
        fund_wallet(self.owner, self.finance, 50)
        fund_wallet(self.owner, self.finance, 70)
        booking, allocation, _ = inspected_booking(self.owner, operations, model, unit)
        self.assert_whole_or_nothing(
            lambda: publish_settlement(
                self.finance,
                "publish",
                booking_id=booking.booking_id,
                allocation_id=allocation.pk,
                expected_revision=0,
                reason="Repair estimate",
                lines=[{"kind": "damaged", "amount_minor": 80, "rationale": "Cracked case"}],
            )
        )
        case = allocation.settlementcase
        revision = case.current_revision
        line = revision.lines.get()
        self.assert_whole_or_nothing(
            lambda: dispute_settlement(
                self.owner,
                "dispute",
                case.pk,
                expected_revision=1,
                reason="Too high",
                lines=[{"line_id": line.pk, "amount_minor": 30}],
            )
        )
        dispute = revision.disputes.get()
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=revision.deadline_exclusive_at
        ):
            self.assert_whole_or_nothing(
                lambda: decide_settlement(
                    self.finance,
                    "decide",
                    case.pk,
                    expected_revision=1,
                    assessed_minor=20,
                    rationale="Reviewed",
                    resolved_disputes=[dispute.pk],
                )
            )


@override_settings(DEMO_MODE=True)
class CompetingMoneyTests(TransactionTestCase):
    def setUp(self):
        private_files(self)
        self.owner = account("competing-owner")
        self.finance = account("competing-finance", "finance")
        self.second = account("competing-second", "finance")

    def race(self, *actions):
        barrier = Barrier(len(actions), timeout=10)

        def attempt(action):
            close_old_connections()
            try:
                barrier.wait()
                action()
                return "done"
            except APIException as error:
                return error.get_codes()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            return list(pool.map(attempt, actions))

    def test_two_staff_approving_one_topup_credit_it_once(self):
        set_operating(self.finance, True)
        topup = matched_topup(self.owner, self.finance, "competing-1")
        review = topup.reviews.first().public_id
        results = self.race(
            *[
                lambda actor=actor: approve_topup(actor, topup.public_id, review)
                for actor in (self.finance, self.second)
            ]
        )
        self.assertEqual(results, ["done", "done"])
        self.assertEqual(Wallet.objects.get().available_minor, 12500)
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_approval_and_rejection_cannot_both_win(self):
        set_operating(self.finance, True)
        for number in range(4):
            topup = matched_topup(self.owner, self.finance, f"competing-{number}")
            review = topup.reviews.first().public_id
            results = self.race(
                lambda topup=topup, review=review: approve_topup(
                    self.finance, topup.public_id, review
                ),
                lambda topup=topup: reject_topup(self.second, topup.public_id, "Not received"),
            )
            self.assertEqual(results.count("done"), 1, results)
        approved = TopUpRequest.objects.filter(state="approved").count()
        self.assertEqual(LedgerEntry.objects.count(), approved)
        reconcile_wallet(Wallet.objects.get().pk)

    def test_correction_and_refund_cannot_use_the_same_money(self):
        for number in range(4):
            source, _ = refund_source(self.owner, self.finance, 100, f"competing-{number}")
            preview = preview_refund(self.owner, 100)["preview_id"]
            self.race(
                lambda source=source: correct_topup(
                    self.finance, source.transfer.topup.public_id, "Wrong transfer"
                ),
                lambda preview=preview, number=number: request_refund(
                    self.owner, f"refund-{number}", preview
                ),
            )
            source.refresh_from_db()
            wallet = Wallet.objects.get()
            self.assertEqual(wallet.available_minor, 0)
            self.assertIn(source.held_minor, (0, 100))
            reconcile_wallet(wallet.pk)

    def test_different_final_outcomes_cannot_both_be_recorded(self):
        source, _ = refund_source(self.owner, self.finance, 100, "competing")
        refund, _ = request_refund(
            self.owner, "request", preview_refund(self.owner, 100)["preview_id"]
        )
        part = refund.parts.get()
        start_refund_part(self.finance, "start", part.pk)
        part.refresh_from_db()
        results = self.race(
            lambda: match_result(self.finance, part, "complete"),
            lambda: match_result(self.second, part, "unsent"),
        )
        self.assertEqual(results.count("done"), 1, results)
        self.assertEqual(
            LedgerEntry.objects.filter(kind__in=["external_refund", "release"]).count(), 1
        )
        reconcile_wallet(source.wallet_id)
