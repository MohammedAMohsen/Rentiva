from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.db import close_old_connections, connection, transaction
from django.test import TestCase, TransactionTestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from rest_framework.test import APIClient

from apps.files.models import FileObject
from apps.files.services import cleanup_file
from apps.rentals.booking_fixtures import customer_fixture, fund_wallet, set_booking_gate
from apps.rentals.models import Booking, Inspection, OperationalIssue, Unit
from apps.rentals.returns import inspect_return
from apps.rentals.test_capacity import make_model

from .models import SettlementDecision
from .settlement_fixtures import inspected_booking
from .settlements import decide_settlement, publish_settlement
from .test_fixtures import account


class FundingProofRetentionReviewTests(TransactionTestCase):
    def create_claim(self):
        cache.clear()
        owner = customer_fixture("review-proof-owner")
        owner.first_name, owner.last_name = "Review", "Customer"
        owner.save(update_fields=["first_name", "last_name"])
        finance = account("review-proof-finance", "finance")
        ops = account("review-proof-ops", "operations")
        set_booking_gate(finance, True)
        model = make_model("review-proof-model")
        model.prices.all().update(daily_minor=20, deposit_minor=100)
        unit = Unit.objects.create(model=model, asset_no="review-proof-unit")
        wallet = fund_wallet(owner, finance, 120)
        revision, allocation, _ = inspected_booking(owner, ops, model, unit)
        published = publish_settlement(
            finance,
            uuid4().hex,
            booking_id=revision.booking_id,
            allocation_id=allocation.pk,
            expected_revision=0,
            reason="Repair estimate under review",
            lines=[
                {
                    "kind": "damaged",
                    "amount_minor": 130,
                    "rationale": "Repair exceeds remaining deposit",
                }
            ],
        )
        self.assertEqual(published.independent_minor, 30)
        return finance, wallet, published

    def clear_repaired_unit(self, published):
        return inspect_return(
            published.inspection.actor, published.case.booking_id, published.case.allocation_id,
            {
                "result": "clear", "accessories": ["Case"], "condition": "Repaired",
                "supersedes": published.inspection_id, "correction_reason": "Repair completed",
            },
        )

    def test_open_claim_preserves_original_funding_proof(self):
        finance, wallet, published = self.create_claim()
        proof = wallet.topups.get().evidence
        old = timezone.now() - timedelta(days=40)
        FileObject.objects.filter(pk=proof.pk).update(
            expires_at=old, retained_until=old, preservation_hold=False
        )
        with TemporaryDirectory() as folder, override_settings(PRIVATE_MEDIA_ROOT=folder):
            self.assertFalse(cleanup_file(proof.pk))
            with patch(
                "apps.wallet.settlements.timezone.now", return_value=published.deadline_exclusive_at
            ):
                decide_settlement(
                    finance, "review-proof-decision", published.case_id,
                    expected_revision=1, assessed_minor=0,
                    rationale="All costs rejected after human review", resolved_disputes=[],
                )
            self.clear_repaired_unit(published)
            self.assertFalse(cleanup_file(proof.pk))
            Booking.objects.filter(pk=published.case.booking_id).update(closed_at=old)
            OperationalIssue.objects.filter(booking_id=published.case.booking_id).update(closed_at=old)
            SettlementDecision.objects.filter(revision__case=published.case).update(decided_at=old)
            Inspection.objects.filter(
                allocation_id=published.case.allocation_id, supersedes__isnull=False
            ).update(recorded_at=old)
            self.assertTrue(cleanup_file(proof.pk))
        proof.refresh_from_db()
        self.assertEqual(proof.state, FileObject.State.PURGED)

    def test_cleanup_waits_for_a_new_revision_holding_the_booking_lock(self):
        finance, wallet, published = self.create_claim()
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=published.deadline_exclusive_at
        ):
            decide_settlement(
                finance, "review-proof-final", published.case_id,
                expected_revision=1, assessed_minor=0,
                rationale="Prior claim resolved", resolved_disputes=[],
            )
        self.clear_repaired_unit(published)
        proof = wallet.topups.get().evidence
        old = timezone.now() - timedelta(days=40)
        Booking.objects.filter(pk=published.case.booking_id).update(closed_at=old)
        OperationalIssue.objects.filter(booking_id=published.case.booking_id).update(closed_at=old)
        SettlementDecision.objects.filter(revision__case=published.case).update(decided_at=old)
        Inspection.objects.filter(
            allocation_id=published.case.allocation_id, supersedes__isnull=False
        ).update(recorded_at=old)
        FileObject.objects.filter(pk=proof.pk).update(expires_at=old, retained_until=old)
        barrier = Barrier(2, timeout=10)
        pids = []

        def cleanup():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                return cleanup_file(proof.pk)
            finally:
                connection.close()

        with TemporaryDirectory() as folder, override_settings(PRIVATE_MEDIA_ROOT=folder):
            with ThreadPoolExecutor(max_workers=1) as pool:
                with transaction.atomic():
                    Booking.objects.select_for_update().get(pk=published.case.booking_id)
                    future = pool.submit(cleanup)
                    barrier.wait()
                    deadline = monotonic() + 5
                    while not future.done() and monotonic() < deadline:
                        with connection.cursor() as cursor:
                            cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pids[0]])
                            if cursor.fetchone()[0]:
                                break
                        sleep(0.01)
                    publish_settlement(
                        finance, "review-proof-new-revision",
                        booking_id=published.case.booking_id,
                        allocation_id=published.case.allocation_id,
                        inspection_id=published.inspection_id,
                        expected_revision=1, reason="New repair facts require review",
                        lines=[
                            {"kind": "damaged", "amount_minor": 20, "rationale": "New repair quote"}
                        ],
                    )
                self.assertFalse(future.result(timeout=10))
        proof.refresh_from_db()
        self.assertEqual(proof.state, FileObject.State.READY)

    @override_settings(ISOLATED_REFUNDS=True, ISOLATED_ACCOUNT_CLOSURE=True)
    def test_closure_winning_identity_lock_refuses_a_new_financial_claim(self):
        from rest_framework.exceptions import PermissionDenied

        from apps.accounts.closure import close_account
        from apps.accounts.models import User

        from .models import LedgerEntry, SettlementRevision
        from .refund_destinations import verify_refund_destination
        from .refund_processing import match_refund_part, start_refund_part
        from .refunds import preview_refund, request_refund

        finance, wallet, published = self.create_claim()
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=published.deadline_exclusive_at
        ):
            decide_settlement(
                finance, "review-close-final", published.case_id,
                expected_revision=1, assessed_minor=0,
                rationale="Prior claim resolved", resolved_disputes=[],
            )
        self.clear_repaired_unit(published)
        owner = wallet.owner
        password = "ReviewFinancialClosure123"
        owner.set_password(password)
        owner.save(update_fields=["password"])
        source = wallet.sources.get()
        destination = verify_refund_destination(
            finance, source.pk, transfer_reference=source.transfer.canonical_reference,
            payer_reference="review-close-payer", account="test-review-close",
            verification_reference="review-close-verified", reason="Trusted original payer",
            expected_version=0,
        )
        preview = preview_refund(owner, 100)
        refund, _ = request_refund(owner, "review-close-refund", preview["preview_id"])
        part = refund.parts.get()
        start_refund_part(finance, "review-close-start", part.pk)
        match_refund_part(
            finance, "review-close-match", part.pk,
            send_reference=part.attempt.send_reference, amount_minor=100, currency="USD",
            destination_id=destination.pk, outcome="complete",
            verification_reference="review-close-complete", reason="Matched full return",
        )
        before = LedgerEntry.objects.count()
        barrier = Barrier(2, timeout=10)
        pids = []

        def publish():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                try:
                    publish_settlement(
                        finance, "review-close-new-claim",
                        booking_id=published.case.booking_id,
                        allocation_id=published.case.allocation_id,
                        inspection_id=published.inspection_id,
                        expected_revision=1, reason="New claim after closure started",
                        lines=[
                            {"kind": "damaged", "amount_minor": 20, "rationale": "New repair"}
                        ],
                    )
                    return "published"
                except PermissionDenied:
                    return "closed"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                User.objects.select_for_update(no_key=True).get(pk=owner.pk)
                future = pool.submit(publish)
                barrier.wait()
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pids[0]])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("Financial publication did not wait for the identity lock.")
                close_account(owner, password)
            self.assertEqual(future.result(timeout=10), "closed")
        owner.refresh_from_db()
        self.assertIsNotNone(owner.closed_at)
        self.assertEqual(SettlementRevision.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.count(), before)


@override_settings(ISOLATED_REFUNDS=True)
class RefundReconciliationQueryReviewTests(TestCase):
    def test_reconciliation_queries_do_not_grow_with_refund_parts(self):
        from .refund_fixtures import refund_source
        from .refund_money import reconcile_refunds
        from .refunds import preview_refund, request_refund

        owner = account("review-query-owner")
        finance = account("review-query-finance", "finance")
        source, _ = refund_source(owner, finance, 10, "review-query")

        def reserve(number):
            preview = preview_refund(owner, 1)
            request_refund(owner, f"review-query-{number}", preview["preview_id"])

        reserve(0)
        with CaptureQueriesContext(connection) as first:
            reconcile_refunds(source.wallet_id)
        for number in range(1, 5):
            reserve(number)
        with CaptureQueriesContext(connection) as many:
            reconcile_refunds(source.wallet_id)
        self.assertEqual(len(many), len(first))


@override_settings(ISOLATED_REFUNDS=True)
class RefundMatrixReviewTests(TestCase):
    def setUp(self):
        from .refund_fixtures import refund_source
        from .refunds import preview_refund, request_refund

        cache.clear()
        self.owner = account("review-matrix-owner")
        self.other = account("review-matrix-other")
        self.finance = account("review-matrix-finance", "finance")
        self.source, _ = refund_source(self.owner, self.finance, 20, "review-matrix")
        preview = preview_refund(self.owner, 10)
        self.refund, _ = request_refund(self.owner, "matrix-request", preview["preview_id"])
        self.part = self.refund.parts.get()
        self.client = APIClient()

    def test_all_preview_variants_satisfy_the_generated_required_fields(self):
        from drf_spectacular.generators import SchemaGenerator

        schemas = SchemaGenerator().get_schema(request=None, public=True)["components"]["schemas"]
        self.client.force_authenticate(self.owner)
        ready = self.client.post(
            "/api/v1/refunds/preview/", {"amount_minor": "1"}, format="json"
        )
        consent = self.client.post(f"/api/v1/refunds/{self.refund.pk}/preview/", {}, format="json")
        fund_wallet(self.other, self.finance, 10)
        self.client.force_authenticate(self.other)
        review = self.client.post(
            "/api/v1/refunds/preview/", {"amount_minor": "10"}, format="json"
        )
        for response in (ready, consent, review):
            self.assertEqual(response.status_code, 200, response.data)
            payload = response.json()
            self.assertFalse(set(schemas["RefundPreview"]["required"]) - set(payload))
            for part in payload["parts"]:
                self.assertFalse(set(schemas["RefundPreviewPart"]["required"]) - set(part))
        self.assertEqual(ready.json()["unverified_minor"], "0")
        self.assertIsNone(ready.json()["parts"][0]["part_id"])
        self.assertEqual(consent.json()["parts"][0]["part_id"], str(self.part.pk))
        self.assertEqual(review.json()["unverified_minor"], "10")

    def test_other_customer_cannot_preview_consent_or_reuse_foreign_preview(self):
        from .refunds import preview_refund

        preview = preview_refund(self.owner, refund_id=self.refund.pk)
        self.client.force_authenticate(self.other)
        for path, body in (
            (f"/api/v1/refunds/{self.refund.pk}/preview/", {}),
            (f"/api/v1/refunds/{self.refund.pk}/consent/", {"preview_id": preview["preview_id"]}),
            ("/api/v1/refunds/", {"preview_id": preview["preview_id"]}),
        ):
            response = self.client.post(
                path, body, format="json", HTTP_IDEMPOTENCY_KEY="other-matrix"
            )
            self.assertEqual(response.status_code, 404, response.data)
        self.source.refresh_from_db()
        self.assertEqual((self.source.available_minor, self.source.held_minor), (10, 10))

    def test_finance_sees_frozen_recipient_and_funding_reference_owner_sees_masked(self):
        from .refund_destinations import verify_refund_destination
        from .refund_processing import start_refund_part

        start_refund_part(self.finance, "matrix-recipient-start", self.part.pk)
        original = self.part.destination
        transfer = self.source.transfer
        new_destination = verify_refund_destination(
            self.finance,
            self.source.pk,
            transfer_reference=transfer.canonical_reference,
            payer_reference=original.payee.payer_reference,
            account="test-review-matrix-updated",
            verification_reference="review-matrix-new-evidence",
            reason="Verified replacement for the same payer",
            expected_version=original.version,
        )
        self.client.force_authenticate(self.finance)
        response = self.client.get(f"/api/v1/staff/refunds/{self.refund.pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        result = response.json()
        self.assertEqual(result["customer_email"], self.owner.email)
        part = result["parts"][0]
        self.assertEqual(part["destination"]["account"], original.account)
        self.assertEqual(part["destination"]["id"], part["attempt"]["destination_id"])
        self.assertNotEqual(part["destination"]["id"], str(new_destination.pk))
        self.assertEqual(part["payer_reference"], original.payee.payer_reference)
        self.assertEqual(part["transfer_reference"], transfer.canonical_reference)
        self.assertEqual(part["topup_id"], str(transfer.topup.public_id))

        self.client.force_authenticate(self.owner)
        response = self.client.get(f"/api/v1/refunds/{self.refund.pk}/")
        self.assertEqual(response.status_code, 200, response.data)
        result = response.json()
        self.assertNotIn("customer_email", result)
        part = result["parts"][0]
        self.assertEqual(part["masked_destination"], f"••••{original.account[-4:]}")
        for field in ("destination", "payer_reference", "transfer_reference", "topup_id"):
            self.assertNotIn(field, part)

    def test_all_finance_routes_require_explicit_finance_grant(self):
        paths = (
            ("get", "/api/v1/staff/refunds/", {}),
            ("get", f"/api/v1/staff/refunds/{self.refund.pk}/", {}),
            ("get", "/api/v1/staff/refund-sources/", {}),
            ("get", "/api/v1/staff/refund-report/", {}),
            ("post", f"/api/v1/staff/refund-sources/{self.source.pk}/destination/", {}),
            ("post", f"/api/v1/staff/refund-parts/{self.part.pk}/start/", {}),
            ("post", f"/api/v1/staff/refund-parts/{self.part.pk}/report/", {}),
            ("post", f"/api/v1/staff/refund-parts/{self.part.pk}/match/", {}),
            ("post", f"/api/v1/staff/refund-parts/{self.part.pk}/reject/", {}),
        )
        for actor in (
            None,
            self.owner,
            account("review-matrix-ops", "operations"),
            account("review-matrix-support", "support"),
            account("review-matrix-manager", "team.manage", "reports.view"),
        ):
            cache.clear()
            self.client.force_authenticate(actor)
            for method, path, body in paths:
                response = getattr(self.client, method)(path, body, format="json")
                self.assertEqual(response.status_code, 403 if actor else 401, (path, response.data))
        self.assertFalse(hasattr(self.part, "attempt"))
