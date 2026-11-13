from tempfile import TemporaryDirectory

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from .test_fixtures import account, set_operating


@override_settings(ISOLATED_REFUNDS=True)
class RefundAccessTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("refund-owner")
        self.other = account("refund-other")
        self.finance = account("refund-finance", "finance")
        self.operations = account("refund-operations", "operations")
        self.manager = account("refund-manager", "reports.view")
        set_operating(self.finance, False)
        self.client = APIClient()

    def test_anonymous_and_ungranted_staff_cannot_read_refunds_or_reports(self):
        for path in ("/api/v1/refunds/", "/api/v1/staff/refunds/", "/api/v1/staff/refund-report/"):
            self.assertEqual(self.client.get(path).status_code, 401)
        for actor in (self.owner, self.operations, self.manager):
            self.client.force_authenticate(actor)
            self.assertEqual(self.client.get("/api/v1/staff/refunds/").status_code, 403)
            self.assertEqual(self.client.get("/api/v1/staff/refund-report/").status_code, 403)

    def test_owner_reads_only_own_empty_list(self):
        self.client.force_authenticate(self.other)
        response = self.client.get("/api/v1/refunds/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)
        self.assertEqual(response["Cache-Control"], "no-store")


@override_settings(ISOLATED_REFUNDS=True)
class RefundWorkflowTests(TestCase):
    def setUp(self):
        from .refund_fixtures import refund_source

        cache.clear()
        self.owner = account("money-owner")
        self.other = account("money-other")
        self.finance = account("money-finance", "finance", "finance.export")
        set_operating(self.finance, False)
        self.first, self.destination = refund_source(self.owner, self.finance, 100, "first")
        self.second, self.second_destination = refund_source(self.owner, self.finance, 80, "second")
        self.wallet = self.first.wallet
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def refund(self, amount=150, key="request"):
        from .refunds import preview_refund, request_refund

        preview = preview_refund(self.owner, amount)
        return request_refund(self.owner, key, preview["preview_id"])[0]

    def match(self, part, outcome="complete", **changes):
        from .models import RefundAttempt
        from .refund_processing import match_refund_part, start_refund_part

        start_refund_part(self.finance, f"start-{part.pk}", part.pk)
        attempt = RefundAttempt.objects.get(part=part)
        values = dict(
            send_reference=attempt.send_reference,
            amount_minor=part.amount_minor,
            currency="USD",
            destination_id=attempt.destination_id,
            outcome=outcome,
            verification_reference=f"matched-{part.pk}",
            reason="Trusted synthetic channel result",
        )
        values.update(changes)
        return match_refund_part(self.finance, f"match-{part.pk}", part.pk, **values)

    def test_a6_two_sources_one_complete_other_unknown_never_resends(self):
        from apps.rentals.booking import BookingConflict

        from .ledger import reconcile_wallet
        from .models import RefundAttempt, RefundPart
        from .refund_processing import reject_refund_part, report_refund_part, start_refund_part

        refund = self.refund()
        first, second = list(refund.parts.all())
        self.assertEqual(
            (first.source_id, first.amount_minor, second.source_id, second.amount_minor),
            (self.first.pk, 100, self.second.pk, 50),
        )
        self.match(first)
        start_refund_part(self.finance, "start-second", second.pk)
        report_refund_part(self.finance, "unknown-second", second.pk, "unknown")
        start_refund_part(self.finance, "another-key", second.pk)
        with self.assertRaises(BookingConflict):
            reject_refund_part(self.finance, "reject-unknown", second.pk, "Blind release")
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (30, 50))
        self.assertEqual(RefundAttempt.objects.count(), 2)
        self.match(second)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (30, 0))
        self.assertEqual(RefundPart.objects.filter(state="complete").count(), 2)
        reconcile_wallet(self.wallet.pk)

    def test_replay_and_preview_consumption_have_one_financial_effect(self):
        from apps.rentals.booking import BookingConflict

        from .models import LedgerEntry, RefundRequest
        from .refunds import preview_refund, request_refund

        preview = preview_refund(self.owner, 140)
        refund, created = request_refund(self.owner, "same", preview["preview_id"])
        self.assertTrue(created)
        for key in ("same", "other"):
            result, created = request_refund(self.owner, key, preview["preview_id"])
            self.assertEqual(result.pk, refund.pk)
            self.assertFalse(created)
        self.assertEqual(RefundRequest.objects.count(), 1)
        self.assertEqual(LedgerEntry.objects.filter(kind="hold").count(), 2)
        with self.assertRaises(BookingConflict):
            request_refund(self.owner, "same", self.refund(1, "tiny").preview_id)

    def test_unverified_source_needs_review_without_inventing_payer(self):
        from apps.rentals.booking_fixtures import fund_wallet

        from .refunds import preview_refund

        fund_wallet(self.other, self.finance, 10)
        result = preview_refund(self.other, 10)
        self.assertEqual(result["state"], "needs_review")
        self.assertIsNone(result["preview_id"])
        self.assertEqual(result["parts"], [])

    def test_changed_destination_invalidates_initial_preview(self):
        from apps.rentals.booking import BookingConflict

        from .refund_destinations import verify_refund_destination
        from .refunds import preview_refund, request_refund

        preview = preview_refund(self.owner, 50)
        verify_refund_destination(
            self.finance,
            self.first.pk,
            transfer_reference=self.first.transfer.canonical_reference,
            payer_reference="payer-first",
            account="test-first-replacement",
            verification_reference="replacement",
            reason="Original unavailable; verified same payee",
            expected_version=1,
        )
        with self.assertRaises(BookingConflict):
            request_refund(self.owner, "stale", preview["preview_id"])
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_minor, 0)

    def test_changed_unsent_destination_requires_fresh_customer_consent(self):
        from apps.rentals.booking import BookingConflict

        from .refund_destinations import verify_refund_destination
        from .refund_processing import start_refund_part
        from .refunds import consent_refund, preview_refund

        refund = self.refund(40)
        part = refund.parts.get()
        replacement = verify_refund_destination(
            self.finance,
            self.first.pk,
            transfer_reference=self.first.transfer.canonical_reference,
            payer_reference="payer-first",
            account="test-alternative",
            verification_reference="alternative",
            reason="Same payee verified",
            expected_version=1,
        )
        with self.assertRaises(BookingConflict):
            start_refund_part(self.finance, "stale-consent", part.pk)
        preview = preview_refund(self.owner, refund_id=refund.pk)
        self.assertEqual(preview["unverified_minor"], "0")
        self.assertEqual(preview["parts"][0]["part_id"], str(part.pk))
        consent_refund(self.owner, "fresh-consent", refund.pk, preview["preview_id"])
        start_refund_part(self.finance, "new-start", part.pk)
        part.refresh_from_db()
        self.assertEqual(part.attempt.destination_id, replacement.pk)

    def test_destination_change_after_start_keeps_frozen_attempt(self):
        from .refund_destinations import verify_refund_destination
        from .refund_processing import start_refund_part

        refund = self.refund(40)
        part = refund.parts.get()
        start_refund_part(self.finance, "before-change", part.pk)
        verify_refund_destination(
            self.finance,
            self.first.pk,
            transfer_reference=self.first.transfer.canonical_reference,
            payer_reference="payer-first",
            account="test-alternative",
            verification_reference="alternative",
            reason="Same payee verified",
            expected_version=1,
        )
        part.refresh_from_db()
        self.assertEqual(part.destination_id, self.destination.pk)
        self.match(part)
        part.refresh_from_db()
        self.assertEqual(part.state, "complete")

    def test_no_redirect_to_another_payee_or_company_receiving_account(self):
        from rest_framework.exceptions import ValidationError

        from .refund_destinations import verify_refund_destination

        for payer, account_value in (
            ("other-payer", "test-elsewhere"),
            ("payer-first", "usd-test-account"),
        ):
            with self.assertRaises(ValidationError):
                verify_refund_destination(
                    self.finance,
                    self.first.pk,
                    transfer_reference=self.first.transfer.canonical_reference,
                    payer_reference=payer,
                    account=account_value,
                    verification_reference="bad",
                    reason="Bad destination",
                    expected_version=1,
                )

    def test_held_money_cannot_be_spent_and_reject_releases_original_source(self):
        from uuid import uuid4

        from .ledger import MoneyConflict, create_hold, reconcile_wallet
        from .models import Hold
        from .refund_processing import reject_refund_part

        refund = self.refund(150)
        with self.assertRaises(MoneyConflict):
            create_hold(self.wallet.pk, self.owner, Hold.Kind.DEPOSIT, uuid4(), 31)
        part = refund.parts.get(source=self.second)
        reject_refund_part(self.finance, "unsent", part.pk, "No attempt was made")
        self.first.refresh_from_db()
        self.second.refresh_from_db()
        self.assertEqual((self.first.available_minor, self.second.available_minor), (0, 80))
        reconcile_wallet(self.wallet.pk)

    def test_matching_rejects_wrong_frozen_amount_and_releases_only_proven_unsent(self):
        from rest_framework.exceptions import ValidationError

        from .ledger import reconcile_wallet

        part = self.refund(50).parts.get()
        with self.assertRaises(ValidationError):
            self.match(part, amount_minor=49)
        part.refresh_from_db()
        self.assertEqual(part.state, "processing")
        self.match(part, "unsent")
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (180, 0))
        reconcile_wallet(self.wallet.pk)

    def test_two_customer_isolation_masking_counts_and_operation_recovery(self):
        refund = self.refund(140)
        detail = self.client.get(f"/api/v1/refunds/{refund.pk}/")
        self.assertEqual(detail.status_code, 200)
        self.assertNotIn(self.destination.account, str(detail.data))
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get("/api/v1/refunds/").data["count"], 0)
        self.assertEqual(self.client.get(f"/api/v1/refunds/{refund.pk}/").status_code, 404)
        self.assertEqual(
            self.client.get("/api/v1/refunds/operations/request/?action=request").status_code, 404
        )
        self.client.force_authenticate(self.owner)
        self.assertEqual(
            self.client.get("/api/v1/refunds/operations/request/?action=request").status_code, 200
        )

    def test_finance_export_separate_grant_revocation_and_no_full_identifiers(self):
        from rest_framework.exceptions import PermissionDenied

        from apps.accounts.models import StaffAccess

        from .refund_processing import start_refund_part

        refund = self.refund(50)
        self.client.force_authenticate(self.finance)
        report = self.client.get("/api/v1/staff/refund-report/?export=true&reconcile=true")
        self.assertEqual(report.status_code, 200)
        self.assertNotIn(self.destination.account, str(report.data))
        StaffAccess.objects.filter(user=self.finance).update(grants=["finance"])
        self.assertEqual(
            self.client.get("/api/v1/staff/refund-report/?export=true").status_code, 403
        )
        StaffAccess.objects.filter(user=self.finance).update(grants=[])
        with self.assertRaises(PermissionDenied):
            start_refund_part(self.finance, "revoked", refund.parts.get().pk)

    def test_read_query_counts_are_bounded(self):
        refund = self.refund(140)
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get("/api/v1/refunds/").status_code, 200)
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get(f"/api/v1/refunds/{refund.pk}/").status_code, 200)

    def test_expired_preview_and_invalid_amounts_fail_without_money_effect(self):
        from datetime import timedelta

        from django.utils import timezone

        from apps.rentals.booking import BookingConflict

        from .models import RefundPreview
        from .refunds import preview_refund, request_refund

        preview = preview_refund(self.owner, 20)
        RefundPreview.objects.filter(pk=preview["preview_id"]).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(BookingConflict):
            request_refund(self.owner, "expired", preview["preview_id"])
        for value in ("0", "-1", "9223372036854775808", 1, True, "1.1"):
            self.assertEqual(
                self.client.post(
                    "/api/v1/refunds/preview/", {"amount_minor": value}, format="json"
                ).status_code,
                400,
            )

    def test_notification_failure_rolls_back_hold_sources_and_request(self):
        from unittest.mock import patch

        from .models import RefundRequest
        from .refunds import preview_refund, request_refund

        preview = preview_refund(self.owner, 120)
        with patch(
            "apps.wallet.refunds.record_result", side_effect=RuntimeError("synthetic failure")
        ):
            with self.assertRaises(RuntimeError):
                request_refund(self.owner, "rollback", preview["preview_id"])
        self.assertFalse(RefundRequest.objects.exists())
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (180, 0))

    def test_refunds_remain_available_with_commercial_gate_closed_and_channel_default_closed(self):
        self.refund(10)
        with override_settings(ISOLATED_REFUNDS=False):
            response = self.client.post(
                "/api/v1/refunds/preview/", {"amount_minor": "1"}, format="json"
            )
        self.assertEqual(response.status_code, 409)

    def test_refund_preserves_old_proof_until_thirty_days_after_latest_matching(self):
        from datetime import timedelta

        from django.utils import timezone

        from apps.files.models import FileObject
        from apps.files.services import cleanup_file

        from .models import RefundPart
        from .refund_processing import reject_refund_part

        with TemporaryDirectory() as folder, override_settings(PRIVATE_MEDIA_ROOT=folder):
            proof = self.first.transfer.topup.evidence
            old = timezone.now() - timedelta(days=40)
            FileObject.objects.filter(pk=proof.pk).update(
                expires_at=old, retained_until=old, preservation_hold=False
            )
            refund = self.refund(100)
            self.assertFalse(cleanup_file(proof.pk))
            part = refund.parts.get()
            reject_refund_part(self.finance, "retention-reject", part.pk, "Never sent")
            self.assertFalse(cleanup_file(proof.pk))
            RefundPart.objects.filter(pk=part.pk).update(closed_at=old)
            self.assertTrue(cleanup_file(proof.pk))
            proof.refresh_from_db()
            self.assertEqual(proof.state, FileObject.State.PURGED)
            self.assertTrue(self.first.transfer.topup.evidence_id)

    def test_abandoned_attempt_scanner_is_idempotent_and_never_moves_money(self):
        from datetime import timedelta

        from django.utils import timezone

        from .models import LedgerEntry, RefundAttempt
        from .refund_processing import start_refund_part
        from .tasks import scan_refund_attempts

        part = self.refund(50).parts.get()
        start_refund_part(self.finance, "abandoned-start", part.pk)
        RefundAttempt.objects.filter(part=part).update(
            started_at=timezone.now() - timedelta(minutes=16)
        )
        before = LedgerEntry.objects.count()
        self.assertEqual(scan_refund_attempts(), 1)
        self.assertEqual(scan_refund_attempts(), 0)
        part.refresh_from_db()
        self.assertEqual(part.state, "unknown")
        self.assertEqual(LedgerEntry.objects.count(), before)

    def test_unavailable_destination_blocks_preview_and_unstarted_attempt(self):
        from apps.rentals.booking import BookingConflict

        from .refund_destinations import verify_refund_destination
        from .refund_processing import start_refund_part
        from .refunds import preview_refund

        refund = self.refund(40)
        part = refund.parts.get()
        verify_refund_destination(
            self.finance,
            self.first.pk,
            transfer_reference=self.first.transfer.canonical_reference,
            payer_reference="payer-first",
            account="test-first",
            verification_reference="unavailable-first",
            reason="Original destination unavailable",
            expected_version=1,
            available=False,
        )
        self.assertEqual(preview_refund(self.owner, 100)["state"], "needs_review")
        with self.assertRaises(BookingConflict):
            preview_refund(self.owner, refund_id=refund.pk)
        with self.assertRaises(BookingConflict):
            start_refund_part(self.finance, "unavailable-start", part.pk)
        self.assertFalse(hasattr(part, "attempt"))
        self.wallet.refresh_from_db()
        self.assertEqual(self.wallet.held_minor, 40)

    def test_unavailability_after_start_keeps_frozen_matching_reference(self):
        from .refund_destinations import verify_refund_destination
        from .refund_processing import start_refund_part

        part = self.refund(40).parts.get()
        start_refund_part(self.finance, "frozen-start", part.pk)
        verify_refund_destination(
            self.finance,
            self.first.pk,
            transfer_reference=self.first.transfer.canonical_reference,
            payer_reference="payer-first",
            account="test-first",
            verification_reference="later-unavailable",
            reason="No new sends to this account",
            expected_version=1,
            available=False,
        )
        self.match(part)
        part.refresh_from_db()
        self.assertEqual(part.state, "complete")
        self.assertEqual(part.attempt.destination_id, self.destination.pk)

    def test_preview_response_contains_the_required_openapi_fields(self):
        import yaml
        from django.conf import settings

        schema = yaml.safe_load(
            (settings.BASE_DIR.parent / "docs/backend/openapi.yaml").read_text()
        )
        components = schema["components"]["schemas"]
        response = self.client.post(
            "/api/v1/refunds/preview/", {"amount_minor": "50"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        for field in components["RefundPreview"]["required"]:
            self.assertIn(field, response.data)
        self.assertEqual(response.data["unverified_minor"], "0")
        for part in response.data["parts"]:
            for field in components["RefundPreviewPart"]["required"]:
                self.assertIn(field, part)
            self.assertIsNone(part["part_id"])
        self.assertTrue(components["RefundPreviewPart"]["properties"]["part_id"]["nullable"])
