"""One transfer is one credit, corrected money stays in, and nobody decides their own case."""

from unittest.mock import patch
from uuid import uuid4

from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from apps.rentals.models import Unit
from apps.rentals.test_capacity import make_model

from .ledger import create_hold, reconcile_wallet, release_hold
from .models import (
    LedgerEntry,
    RefundAttempt,
    RefundDestination,
    RefundRequest,
    SettlementCase,
    TopUpRequest,
    VerifiedTransfer,
)
from .refund_destination_reviews import request_destination_review
from .refund_fixtures import refund_source
from .refund_processing import start_refund_part
from .refunds import preview_refund, request_refund
from .services import correct_topup
from .settlement_fixtures import inspected_booking
from .test_fixtures import account, set_operating, upload_proof
from .test_integrity import private_files

API = "/api/v1"
ALL_GRANTS = ("team.manage", "settings.manage", "finance", "operations", "support")


class GuardCase(TestCase):
    def setUp(self):
        private_files(self)
        self.owner = customer_fixture("guard-owner")
        self.owner.first_name, self.owner.last_name = "Rental", "Customer"
        self.owner.save()
        self.other = account("guard-other")
        self.finance = account("guard-finance", "finance")
        self.client = APIClient()

    def post(self, actor, path, data, key=None):
        self.client.force_authenticate(actor)
        return self.client.post(
            f"{API}/{path}", data, format="json", HTTP_IDEMPOTENCY_KEY=key or uuid4().hex
        )


@override_settings(DEMO_MODE=True)
class SameTransferTests(GuardCase):
    def setUp(self):
        super().setUp()
        set_operating(self.finance, True)

    def submit(self, owner, reference):
        with self.captureOnCommitCallbacks(execute=True):
            proof = upload_proof(owner)
        response = self.post(
            owner,
            "topups/",
            {
                "evidence_id": str(proof.public_id),
                "requested_minor": "500",
                "submitted_reference": reference,
            },
        )
        self.assertEqual(response.status_code, 201, response.data)
        return TopUpRequest.objects.get(public_id=response.data["id"])

    def approve(self, topup, reference):
        return self.post(
            self.finance,
            f"staff/topups/{topup.public_id}/review-and-approve/",
            {"reference": reference, "amount_minor": "500", "transferred_on": "2026-11-10"},
        )

    def test_one_transfer_written_differently_is_credited_once_and_explained(self):
        first = self.submit(self.owner, "TX-ab 12")
        self.assertEqual(first.submitted_reference, "TX-ab12")
        self.assertEqual(self.approve(first, "TX-ab12").data["state"], "approved")
        spellings = ("tx-AB12", "\u200f TX - ab\u00a012 ", "TX-ab١٢", "TX-ab۱۲")
        for written in spellings:
            with self.subTest(written=written):
                second = self.submit(self.other, written)
                refused = self.approve(second, written)
                self.assertEqual(refused.status_code, 409, refused.data)
                self.assertEqual(refused.data["code"], "transfer_already_verified")
                self.assertEqual(refused.data["topup_id"], str(first.public_id))
                self.assertEqual(refused.data["reference"], "TX-ab12")
                self.assertIn("already", refused.data["detail"])
                second.refresh_from_db()
                self.assertEqual(second.state, "submitted")
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_two_step_approval_gives_the_same_reason(self):
        first = self.submit(self.owner, "TX-ab12")
        self.approve(first, "TX-ab12")
        second = self.submit(self.other, "tx-ab12")
        matched = self.post(
            self.finance,
            f"staff/topups/{second.public_id}/match/",
            {
                "institution": "rentiva-test",
                "receiving_account": "usd-test-account",
                "currency": "USD",
                "reference": "TX-AB12",
                "amount_minor": "500",
                "transferred_on": "2026-11-10",
            },
        )
        # The same reference in another letter case is not a discrepancy to clarify.
        self.assertEqual(matched.data["state"], "matched")
        refused = self.post(
            self.finance,
            f"staff/topups/{second.public_id}/approve/",
            {"review_id": matched.data["review"]["id"]},
        )
        self.assertEqual(refused.status_code, 409, refused.data)
        self.assertEqual(refused.data["topup_id"], str(first.public_id))
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_replayed_approval_accepts_another_spelling_of_its_own_reference(self):
        topup = self.submit(self.owner, "TX-ab12")
        self.approve(topup, "TX-ab12")
        self.assertEqual(self.approve(topup, "tx- ab١٢").status_code, 200)
        self.assertEqual(LedgerEntry.objects.count(), 1)

    def test_different_references_stay_different(self):
        cases = ((self.owner, "TX-12"), (self.other, "TX-121"), (self.other, "TX12"))
        for owner, reference in cases:
            self.assertEqual(
                self.approve(self.submit(owner, reference), reference).data["state"], "approved"
            )
        self.assertEqual(LedgerEntry.objects.count(), 3)

    def test_the_database_refuses_another_letter_case(self):
        fund_wallet(self.owner, self.finance, 10)
        fund_wallet(self.other, self.finance, 10)
        first, second = VerifiedTransfer.objects.order_by("pk")
        with self.assertRaises(IntegrityError), transaction.atomic():
            VerifiedTransfer.objects.filter(pk=second.pk).update(
                canonical_reference=first.canonical_reference.upper()
            )


@override_settings(DEMO_MODE=True)
class CorrectedSourceTests(GuardCase):
    def start(self, part):
        return self.post(self.finance, f"staff/refund-parts/{part.pk}/start/", {})

    def refund(self, amount):
        preview = self.post(self.owner, "refunds/preview/", {"amount_minor": str(amount)})
        self.assertEqual(preview.status_code, 200, preview.data)
        refund, _ = request_refund(self.owner, uuid4().hex, preview.data["preview_id"])
        return refund

    def test_only_the_corrected_part_is_blocked(self):
        wrong, _ = refund_source(self.owner, self.finance, 300, "wrong")
        refund_source(self.owner, self.finance, 500, "good")
        refund = self.refund(600)
        correct_topup(self.finance, wrong.transfer.topup.public_id, "The transfer never arrived")
        blocked, allowed = refund.parts.all()
        refused = self.start(blocked)
        self.assertEqual(refused.status_code, 409, refused.data)
        self.assertEqual(refused.data["code"], "refund_source_corrected")
        self.assertIn("corrected", refused.data["detail"])
        self.assertEqual(refused.data["topup_id"], str(wrong.transfer.topup.public_id))
        self.assertFalse(RefundAttempt.objects.exists())
        self.assertEqual(self.start(allowed).status_code, 200)
        rejected = self.post(
            self.finance, f"staff/refund-parts/{blocked.pk}/reject/", {"reason": "Not received"}
        )
        self.assertEqual(rejected.data["state"], "rejected")
        reconcile_wallet(wrong.wallet_id)

    def test_released_money_from_a_corrected_source_is_skipped(self):
        wrong, _ = refund_source(self.owner, self.finance, 300, "wrong")
        hold = create_hold(wrong.wallet_id, self.owner, "deposit", uuid4(), 200)
        correct_topup(self.finance, wrong.transfer.topup.public_id, "The transfer never arrived")
        good, _ = refund_source(self.owner, self.finance, 500, "good")
        release_hold(wrong.wallet_id, self.owner, hold.pk, uuid4(), 200)
        # 700 is available, and 500 of it came from a real transfer.
        refused = self.post(self.owner, "refunds/preview/", {"amount_minor": "501"})
        self.assertEqual(refused.status_code, 409, refused.data)
        self.assertEqual(refused.data["code"], "refund_source_corrected")
        self.assertEqual(refused.data["refundable_minor"], "500")
        review = self.post(self.owner, "refund-destination-reviews/", {"amount_minor": "501"})
        self.assertEqual(review.data["code"], "refund_source_corrected")
        refund = self.refund(500)
        self.assertEqual([part.source_id for part in refund.parts.all()], [good.pk])
        self.assertEqual(self.start(refund.parts.get()).status_code, 200)

    def test_an_open_review_does_not_wait_for_a_corrected_source(self):
        wrong = fund_wallet(self.owner, self.finance, 300).sources.get()
        hold = create_hold(wrong.wallet_id, self.owner, "deposit", uuid4(), 200)
        review, _ = request_destination_review(self.owner, 100)
        self.assertEqual(review.state, "needs_review")
        correct_topup(self.finance, wrong.transfer.topup.public_id, "The transfer never arrived")
        release_hold(wrong.wallet_id, self.owner, hold.pk, uuid4(), 200)
        self.client.force_authenticate(self.owner)
        path = f"{API}/refund-destination-reviews/{review.pk}/"
        self.assertEqual(self.client.get(path).data["state"], "balance_changed")

    def test_an_authorization_on_a_corrected_source_frees_the_other_money(self):
        wrong = fund_wallet(self.owner, self.finance, 300).sources.get()
        path = "refund-destination-reviews/authorize/"
        plan = preview_refund(self.owner, 100)
        first = self.post(
            self.owner, path, {"preview_id": str(plan["authorization_preview_id"])}
        )
        self.assertEqual(first.data["state"], "needs_review")
        correct_topup(self.finance, wrong.transfer.topup.public_id, "The transfer never arrived")
        good = fund_wallet(self.owner, self.finance, 500).sources.latest("pk")
        self.client.force_authenticate(self.finance)
        queue = self.client.get(f"{API}/staff/refund-destination-reviews/")
        self.assertEqual(queue.data["count"], 0)
        self.client.force_authenticate(self.owner)
        stale = self.client.get(f"{API}/refund-destination-reviews/{first.data['id']}/")
        self.assertEqual(stale.data["state"], "balance_changed")
        plan = preview_refund(self.owner, 100)
        again = self.post(
            self.owner, path, {"preview_id": str(plan["authorization_preview_id"])}
        )
        self.assertEqual(again.data["state"], "needs_review", again.data)
        self.client.force_authenticate(self.finance)
        detail = self.client.get(f"{API}/staff/refund-destination-reviews/{again.data['id']}/")
        self.assertEqual([row["source_id"] for row in detail.data["sources"]], [good.pk])

    def test_a_correction_leaves_authorizations_on_other_sources_open(self):
        fund_wallet(self.owner, self.finance, 300)
        plan = preview_refund(self.owner, 100)
        review = self.post(
            self.owner,
            "refund-destination-reviews/authorize/",
            {"preview_id": str(plan["authorization_preview_id"])},
        )
        other = fund_wallet(self.owner, self.finance, 500).sources.latest("pk")
        correct_topup(self.finance, other.transfer.topup.public_id, "The transfer never arrived")
        self.client.force_authenticate(self.owner)
        path = f"{API}/refund-destination-reviews/{review.data['id']}/"
        self.assertEqual(self.client.get(path).data["state"], "needs_review")

    def test_an_authorization_never_reserves_corrected_money(self):
        source = fund_wallet(self.owner, self.finance, 300).sources.get()
        hold = create_hold(source.wallet_id, self.owner, "deposit", uuid4(), 200)
        plan = preview_refund(self.owner, 100)
        self.post(
            self.owner,
            "refund-destination-reviews/authorize/",
            {"preview_id": str(plan["authorization_preview_id"])},
        )
        correct_topup(self.finance, source.transfer.topup.public_id, "The transfer never arrived")
        release_hold(source.wallet_id, self.owner, hold.pk, uuid4(), 200)
        verified = self.post(
            self.finance,
            f"staff/refund-sources/{source.pk}/destination/",
            {
                "transfer_reference": source.transfer.canonical_reference,
                "payer_reference": "payer",
                "account": "test-late",
                "verification_reference": "late",
                "reason": "Late evidence",
                "expected_version": 0,
            },
        )
        self.assertEqual(verified.status_code, 200, verified.data)
        self.assertFalse(RefundRequest.objects.exists())


@override_settings(DEMO_MODE=True)
class OwnCaseTests(GuardCase):
    """The shop owner is no exception."""

    def setUp(self):
        super().setUp()
        self.boss = customer_fixture("guard-boss")
        type(self.boss.staffaccess).objects.filter(user=self.boss).update(grants=list(ALL_GRANTS))
        self.boss.first_name, self.boss.last_name = "Shop", "Owner"
        self.boss.is_staff = self.boss.is_superuser = True
        self.boss.save()

    def assert_refused(self, path, data):
        response = self.post(self.boss, path, data)
        self.assertEqual(response.status_code, 403, (path, response.data))
        self.assertEqual(response.data["code"], "own_account_refused", path)

    def test_own_topup_needs_a_colleague(self):
        set_operating(self.finance, True)
        with self.captureOnCommitCallbacks(execute=True):
            proof = upload_proof(self.boss)
        created = self.post(
            self.boss,
            "topups/",
            {
                "evidence_id": str(proof.public_id),
                "requested_minor": "500",
                "submitted_reference": "own-1",
            },
        )
        self.assertEqual(created.status_code, 201)
        path = f"staff/topups/{created.data['id']}/"
        approval = {"reference": "own-1", "amount_minor": "500", "transferred_on": "2026-11-10"}
        self.assert_refused(f"{path}review-and-approve/", approval)
        self.assert_refused(f"{path}reject/", {"reason": "x"})
        self.assertEqual(
            self.post(self.finance, f"{path}review-and-approve/", approval).data["state"],
            "approved",
        )
        self.assert_refused(f"{path}correct/", {"reason": "x"})
        self.client.force_authenticate(self.boss)
        self.assertEqual(self.client.get(f"{API}/{path}").status_code, 200)

    def test_own_refund_needs_a_colleague(self):
        source, destination = refund_source(self.boss, self.finance, 500, "own")
        refund, _ = request_refund(
            self.boss, "own", preview_refund(self.boss, 200)["preview_id"]
        )
        part = refund.parts.get()
        base = f"staff/refund-parts/{part.pk}/"
        self.assert_refused(f"{base}start/", {})
        self.assert_refused(f"{base}reject/", {"reason": "x"})
        self.assert_refused(
            f"staff/refund-sources/{source.pk}/destination/",
            {
                "transfer_reference": source.transfer.canonical_reference,
                "payer_reference": "payer-own",
                "account": "test-other",
                "verification_reference": "own-check",
                "reason": "x",
                "expected_version": 1,
            },
        )
        self.assertEqual(RefundDestination.objects.get().pk, destination.pk)
        start_refund_part(self.finance, "start", part.pk)
        self.assert_refused(f"{base}report/", {"outcome": "sent"})
        self.assert_refused(
            f"{base}match/",
            {
                "send_reference": str(RefundAttempt.objects.get().send_reference),
                "amount_minor": "200",
                "currency": "USD",
                "destination_id": str(destination.pk),
                "outcome": "complete",
                "verification_reference": "own-bank",
                "reason": "x",
            },
        )

    def test_own_claim_needs_a_colleague(self):
        operations = account("guard-operations", "operations")
        set_booking_gate(account("guard-manager", "settings.manage"), True)
        model = make_model("guard-camera")
        model.prices.all().update(daily_minor=20, deposit_minor=100)
        unit = Unit.objects.create(model=model, asset_no="guard-unit")
        fund_wallet(self.boss, self.finance, 500)
        booking, allocation, _ = inspected_booking(self.boss, operations, model, unit)
        claim = {
            "booking_id": str(booking.booking_id),
            "allocation_id": allocation.pk,
            "expected_revision": 0,
            "reason": "Repair",
            "lines": [{"kind": "damaged", "amount_minor": "80", "rationale": "Crack"}],
        }
        self.assert_refused("staff/settlements/", claim)
        self.assertEqual(self.post(self.finance, "staff/settlements/", claim).status_code, 201)
        case = SettlementCase.objects.get()
        with patch(
            "apps.wallet.settlements.timezone.now",
            return_value=case.current_revision.deadline_exclusive_at,
        ):
            self.assert_refused(
                f"staff/settlements/{case.pk}/decide/",
                {
                    "expected_revision": 1,
                    "assessed_minor": "0",
                    "rationale": "x",
                    "resolved_disputes": [],
                },
            )
        self.assertFalse(LedgerEntry.objects.filter(kind="settlement").exists())
