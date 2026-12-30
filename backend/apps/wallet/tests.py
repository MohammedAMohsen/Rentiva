from datetime import timedelta
from io import BytesIO
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.signing import TimestampSigner
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.exceptions import NotFound, PermissionDenied
from rest_framework.test import APITestCase

from apps.accounts.models import AuditEvent, OperatingState, StaffAccess
from apps.accounts.operating import CommercialOperationsDisabled
from apps.files.models import FileObject
from apps.files.services import cleanup_file
from apps.files.storage import private_storage
from apps.notifications.models import Delivery, Event, Notification

from .ledger import LedgerBalanceError, MoneyConflict, create_hold, reconcile_wallet, release_hold
from .models import FundingSource, Hold, LedgerEntry, TopUpRequest, VerifiedTransfer, Wallet
from .services import approve_topup, correct_topup, match_transfer, submit_topup
from .test_fixtures import account, match_values, receipt, set_operating, upload_proof

API = "/api/v1"


@override_settings(DEMO_MODE=True)
class WalletTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = account("topup-owner")
        cls.other = account("topup-other")
        cls.finance = account("topup-finance", "finance")
        cls.support = account("topup-support", "support")
        cls.operations = account("topup-operations", "operations")
        cls.manager = account("topup-manager", "settings.manage", "team.manage")
        set_operating(cls.manager, True)

    def setUp(self):
        cache.clear()
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        storage = override_settings(PRIVATE_MEDIA_ROOT=temporary.name)
        storage.enable()
        self.addCleanup(storage.disable)

    def proof(self, owner=None, **kwargs):
        with self.captureOnCommitCallbacks(execute=True):
            proof = upload_proof(owner or self.owner, **kwargs)
        proof.refresh_from_db()
        self.assertEqual(proof.state, FileObject.State.READY)
        return proof

    def case(self, owner=None, amount=12500, reference="000071"):
        owner = owner or self.owner
        return submit_topup(owner, self.proof(owner).public_id, amount, reference)[0]

    def approved(self, owner=None, amount=12500, reference="000071"):
        topup = self.case(owner, amount, reference)
        match_transfer(self.finance, topup.public_id, **match_values(reference, amount))
        approve_topup(self.finance, topup.public_id, topup.reviews.first().public_id)
        topup.refresh_from_db()
        return topup

    def as_user(self, user):
        self.client.force_authenticate(user)

    def finance_action(self, topup, action, data):
        self.as_user(self.finance)
        return self.client.post(
            f"{API}/staff/topups/{topup.public_id}/{action}/", data, format="json"
        )

    def case_detail(self, topup, *, staff=False):
        prefix = "staff/" if staff else ""
        return self.client.get(f"{API}/{prefix}topups/{topup.public_id}/")

    def set_channel(self, expected=None, **changes):
        self.as_user(self.manager)
        return self.client.put(
            f"{API}/staff/topup-channel/",
            {
                "expected_channel_id": expected,
                "institution": "preview-provider",
                "institution_name": "Preview Bank",
                "beneficiary": "Rentiva Test",
                "receiving_account": "sample-123",
                **changes,
            },
            format="json",
        )

    def review_and_approve(self, topup, **changes):
        return self.finance_action(topup, "review-and-approve", {
            "reference": topup.submitted_reference,
            "amount_minor": str(topup.requested_minor),
            "transferred_on": "2026-11-10",
            **changes,
        })

    def test_channel_uses_settings_permission_and_can_be_prepared_while_closed(self):
        set_operating(self.manager, False)
        path = f"{API}/staff/topup-channel/"
        for user in [self.finance, self.owner]:
            self.as_user(user)
            self.assertEqual(self.client.get(path).status_code, 403)
            self.assertEqual(self.client.put(path, {}, format="json").status_code, 403)
        first = self.set_channel().json()["channel"]
        self.assertEqual(self.set_channel().json()["channel"], first)
        self.assertEqual(self.set_channel(beneficiary="New beneficiary").status_code, 409)
        self.assertEqual(AuditEvent.objects.filter(action="topup.channel_changed").count(), 1)
        self.as_user(self.owner)
        self.assertIsNone(self.client.get(f"{API}/topups/instructions/").json()["channel"])
        set_operating(self.manager, True)
        self.assertEqual(self.client.get(f"{API}/topups/instructions/").json()["channel"], first)

    def test_new_requests_pin_the_displayed_channel_and_approve_in_one_action(self):
        with_legacy_account = self.case(self.other, reference="legacy-1")
        first = self.set_channel().json()["channel"]
        updated = self.set_channel(first["id"], receiving_account="sample-456").json()["channel"]
        self.as_user(self.owner)
        self.assertEqual(self.client.get(f"{API}/topups/instructions/").json()["channel"], updated)
        response = self.client.post(f"{API}/topups/", {
            "channel_id": first["id"], "submitted_reference": "receipt-4",
            "requested_minor": "12500", "evidence_id": str(self.proof().public_id),
        }, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        topup = TopUpRequest.objects.get(public_id=response.json()["id"])
        self.assertEqual(self.case_detail(topup).json()["channel"], first)
        for _ in range(2):
            response = self.review_and_approve(topup)
            self.assertEqual(response.status_code, 200, response.data)
            self.assertEqual(response.json()["state"], "approved")
            self.assertEqual(response.json()["channel"], first)
        self.assertEqual(topup.reviews.count(), 1)
        self.assertEqual(LedgerEntry.objects.filter(wallet=topup.wallet).count(), 1)
        self.assertEqual(VerifiedTransfer.objects.get(topup=topup).receiving_account, "sample-123")
        self.assertEqual(self.review_and_approve(topup, amount_minor="100").status_code, 409)
        old = self.review_and_approve(with_legacy_account).json()
        self.assertEqual(old["channel"]["receiving_account"], "usd-test-account")
        self.assertEqual(old["state"], "approved")

    def test_combined_action_blocks_duplicate_after_display_details_are_updated(self):
        first = self.set_channel().json()["channel"]
        original = self.case()
        self.assertEqual(self.review_and_approve(original).json()["state"], "approved")
        changed_code = self.set_channel(first["id"], institution="different-provider")
        self.assertEqual(changed_code.status_code, 409)
        self.assertEqual(changed_code.json()["code"], "topup_account_institution_changed")
        self.assertEqual(
            self.set_channel(first["id"], receiving_account="usd-test-account").status_code, 409
        )
        renamed = self.set_channel(first["id"], institution_name="Renamed Preview Bank")
        self.assertEqual(renamed.status_code, 200)
        duplicate = self.case(self.other)
        result = self.review_and_approve(duplicate)
        self.assertEqual(result.status_code, 409, result.data)
        self.assertEqual(result.json()["code"], "transfer_already_verified")
        self.assertFalse(duplicate.reviews.exists())
        self.assertFalse(LedgerEntry.objects.filter(wallet=duplicate.wallet).exists())

    def test_discrepancy_requires_recorded_details_and_documented_customer_confirmation(self):
        topup = self.case()
        changed = {"amount_minor": "11500"}
        self.assertEqual(self.review_and_approve(topup, **changed, customer_confirmed=True,
                                               note="Customer accepted").status_code, 400)
        recorded = self.review_and_approve(topup, **changed).json()
        review_id = recorded["review"]["id"]
        self.assertEqual(recorded["state"], "needs_matching")
        self.as_user(self.owner)
        customer_detail = self.case_detail(topup).json()
        self.assertEqual(customer_detail["review_status"], "customer_confirmation_required")
        self.assertNotIn("review", customer_detail)
        self.assertFalse(LedgerEntry.objects.exists())
        self.assertEqual(self.review_and_approve(topup, **changed, customer_confirmed=True,
                                               previous_review_id=review_id).status_code, 400)
        response = self.review_and_approve(topup, **changed, customer_confirmed=True,
                                           previous_review_id=review_id, note="Customer accepted")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.json()["state"], "approved")
        self.assertEqual(LedgerEntry.objects.get().delta_available, 11500)

    def test_wallet_is_private_and_an_empty_read_has_no_write(self):
        self.assertEqual(self.client.get(f"{API}/wallet/").status_code, 401)
        self.assertEqual(self.client.get(f"{API}/wallet/ledger/").status_code, 401)
        self.assertEqual(self.client.get(f"{API}/topups/").status_code, 401)
        self.as_user(self.owner)
        self.assertEqual(
            self.client.get(f"{API}/wallet/").json(),
            {"currency": "USD", "exponent": 2, "available_minor": "0", "held_minor": "0"},
        )
        self.assertFalse(Wallet.objects.exists())
        topup = self.approved()
        self.assertEqual(self.client.get(f"{API}/wallet/").json()["available_minor"], "12500")
        with self.assertNumQueries(2):
            entries = self.client.get(f"{API}/wallet/ledger/").json()
        self.assertEqual(entries["count"], 1)
        self.assertEqual(entries["results"][0]["delta_available"], "12500")
        self.as_user(self.other)
        self.assertEqual(self.client.get(f"{API}/wallet/ledger/").json()["count"], 0)
        self.assertEqual(self.client.get(f"{API}/topups/").json()["count"], 0)
        self.assertEqual(self.case_detail(topup).status_code, 404)

    def test_gate_blocks_new_obligations_with_no_rows_and_serves_existing_topup(self):
        pending = self.case()
        proof = self.proof(self.other)
        set_operating(self.manager, False)
        self.as_user(self.other)
        body = {
            "evidence_id": str(proof.public_id),
            "requested_minor": "100",
            "submitted_reference": "0099",
            "topups_enabled": True,
        }
        response = self.client.post(f"{API}/topups/", body, format="json")
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()["code"], "commercial_operations_disabled")
        with self.assertRaises(CommercialOperationsDisabled):
            submit_topup(self.other, proof.public_id, 100, "0099")
        self.assertEqual(TopUpRequest.objects.count(), 1)
        self.assertFalse(Wallet.objects.filter(owner=self.other).exists())
        self.assertFalse(LedgerEntry.objects.exists())
        # Only the top-up accepted before the gate closed was announced.
        self.assertEqual(
            set(Event.objects.values_list("resource_ref", flat=True)), {pending.public_id}
        )
        proof.refresh_from_db()
        self.assertFalse(proof.preservation_hold)
        match_transfer(self.finance, pending.public_id, **match_values())
        approve_topup(self.finance, pending.public_id, pending.reviews.first().public_id)
        reconcile_wallet(pending.wallet_id)

    def test_demo_mode_alone_does_not_open_topups(self):
        proof = self.proof()
        set_operating(self.manager, False)
        self.assertEqual(
            self.client.get(f"{API}/operating-status/").json(),
            {"rentals_enabled": False, "topups_enabled": False, "gateway_enabled": False},
        )
        with self.assertRaises(CommercialOperationsDisabled):
            submit_topup(self.owner, proof.public_id, 100, "008")
        self.assertFalse(Wallet.objects.exists())

    def test_missing_currency_or_demo_mode_never_accepts_a_topup(self):
        proof = self.proof()
        with override_settings(DEMO_MODE=False):
            with self.assertRaises(CommercialOperationsDisabled):
                submit_topup(self.owner, proof.public_id, 100, "008")
            self.assertFalse(self.client.get(f"{API}/operating-status/").json()["topups_enabled"])
        version = OperatingState.objects.get().active_version
        version.configuration = {}
        version.save(update_fields=["configuration"])
        with self.assertRaises(CommercialOperationsDisabled):
            submit_topup(self.owner, proof.public_id, 100, "008")
        self.assertFalse(Wallet.objects.exists())

    def test_submission_is_idempotent_and_checks_proof_owner_and_purpose(self):
        proof = self.proof()
        body = {
            "evidence_id": str(proof.public_id),
            "requested_minor": "12500",
            "submitted_reference": "000071",
            "wallet": 999,
            "currency": "EUR",
            "state": "approved",
        }
        self.as_user(self.other)
        self.assertEqual(self.client.post(f"{API}/topups/", body, format="json").status_code, 404)
        self.as_user(self.owner)
        response = self.client.post(f"{API}/topups/", body, format="json")
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.json()["state"], "submitted")
        self.assertEqual(response.json()["currency"], "USD")
        replay = self.client.post(f"{API}/topups/", body, format="json")
        self.assertEqual((replay.status_code, replay.json()), (200, response.json()))
        changed = self.client.post(f"{API}/topups/", body | {"requested_minor": "1"}, format="json")
        self.assertEqual(changed.status_code, 409)
        with self.captureOnCommitCallbacks(execute=True):
            avatar = self.client.post(
                f"{API}/files/",
                {"purpose": "avatar", "file": receipt()},
                format="multipart",
            )
        wrong_purpose = self.client.post(
            f"{API}/topups/",
            body | {"evidence_id": avatar.json()["id"]},
            format="json",
        )
        self.assertEqual(wrong_purpose.status_code, 404)
        self.assertEqual(TopUpRequest.objects.count(), 1)

    def test_integer_strings_are_required_and_bounded(self):
        proof = self.proof()
        self.as_user(self.owner)
        for amount in (0, 5, True, "0", "-1", "1.5", "9223372036854775808", "٢٥"):
            with self.subTest(amount=amount):
                # A field validation test is independent of the route's hourly budget.
                from .serializers import TopUpSubmitSerializer

                serializer = TopUpSubmitSerializer(
                    data={
                        "evidence_id": str(proof.public_id),
                        "requested_minor": amount,
                        "submitted_reference": "000071",
                    }
                )
                self.assertFalse(serializer.is_valid())
                self.assertIn("requested_minor", serializer.errors)
        response = self.client.post(
            f"{API}/topups/",
            {
                "evidence_id": str(proof.public_id),
                "requested_minor": "10",
                "submitted_reference": "000071?",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(TopUpRequest.objects.exists())

    def test_finance_roles_and_download_reference_are_rechecked(self):
        topup = self.case()
        self.as_user(self.finance)
        detail = self.case_detail(topup, staff=True).json()
        self.assertEqual(detail["customer_email"], self.owner.email)
        proof = detail["proof"]
        path = proof["download_url"]
        reference = {"HTTP_X_FILE_REFERENCE": proof["download_reference"]}
        download = self.client.get(path, **reference)
        self.assertEqual(download.status_code, 200)
        self.assertEqual(download["Cache-Control"], "private, no-store")
        self.assertEqual(download["X-Content-Type-Options"], "nosniff")
        self.assertTrue(b"".join(download.streaming_content))
        for user in (self.other, self.support, self.operations, self.manager):
            self.as_user(user)
            self.assertEqual(self.client.get(path, **reference).status_code, 404)
            self.assertEqual(self.client.get(f"{API}/staff/topups/").status_code, 403)
            self.assertEqual(
                self.client.post(f"{API}/staff/topups/{topup.public_id}/approve/", {}).status_code,
                403,
            )
            with self.assertRaises(PermissionDenied):
                approve_topup(user, topup.public_id, uuid4())
        StaffAccess.objects.filter(user=self.finance).update(grants=[])
        self.as_user(self.finance)
        self.assertEqual(self.client.get(path, **reference).status_code, 404)
        self.assertEqual(self.case_detail(topup, staff=True).status_code, 403)
        self.as_user(self.owner)
        owner_proof = self.case_detail(topup).json()["proof"]
        owner_reference = {"HTTP_X_FILE_REFERENCE": owner_proof["download_reference"]}
        self.assertEqual(self.client.get(path, **reference).status_code, 404)
        response = self.client.get(path, **owner_reference)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(b"".join(response.streaming_content))
        with patch.object(TimestampSigner, "timestamp", return_value="1"):
            expired = self.case_detail(topup).json()["proof"]["download_reference"]
        self.assertEqual(self.client.get(path, HTTP_X_FILE_REFERENCE=expired).status_code, 404)
        other = self.case(self.other)
        self.assertEqual(
            self.client.get(
                f"{API}/topups/{other.public_id}/proof/", **owner_reference
            ).status_code,
            404,
        )

    def test_mismatch_requires_recorded_clarification_and_a_current_review(self):
        topup = self.case()
        match = match_values(amount="12300")
        match["transferred_on"] = match["transferred_on"].isoformat()
        premature = self.finance_action(
            topup,
            "match",
            match | {"customer_confirmed": True, "note": "Clarified"},
        )
        self.assertEqual(premature.status_code, 400, premature.data)
        first = self.finance_action(topup, "match", match)
        self.assertEqual(first.status_code, 200, first.data)
        self.assertEqual(first.json()["state"], "needs_matching")
        first_id = first.json()["review"]["id"]
        self.assertEqual(
            self.finance_action(topup, "approve", {"review_id": first_id}).status_code, 409
        )
        self.assertFalse(LedgerEntry.objects.exists())
        clarification = match | {
            "previous_review_id": first_id,
            "customer_confirmed": True,
            "note": "Synthetic reply",
        }
        resolved = self.finance_action(topup, "match", clarification)
        self.assertEqual(resolved.json()["state"], "matched")
        replayed = self.finance_action(topup, "match", clarification).json()
        self.assertEqual(replayed["review"], resolved.json()["review"])
        self.assertEqual(self.finance_action(topup, "match", match).status_code, 409)
        self.assertEqual(
            self.finance_action(topup, "approve", {"review_id": first_id}).status_code, 409
        )
        approval = {"review_id": resolved.json()["review"]["id"]}
        result = self.finance_action(topup, "approve", approval)
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.json()["verified_minor"], "12300")
        replayed = self.finance_action(topup, "approve", approval).json()
        self.assertEqual(replayed["verified_minor"], result.json()["verified_minor"])
        self.assertEqual(VerifiedTransfer.objects.get().canonical_reference, "000071")
        self.assertEqual(LedgerEntry.objects.count(), 1)
        approved = Notification.objects.get(event__kind="topup.approved")
        self.assertEqual(approved.recipient, self.owner)
        self.assertEqual(approved.delivery_set.get().state, "pending")
        self.as_user(self.owner)
        owner_view = self.case_detail(topup).json()
        self.assertNotIn("review", owner_view)
        self.assertNotIn("correction_reason", owner_view)
        self.assertNotIn("customer_email", owner_view)
        self.assertEqual(owner_view["requested_minor"], "12500")
        reconcile_wallet(topup.wallet_id)

    def test_uncertain_identity_and_wrong_scope_cannot_be_approved(self):
        topup = self.case()
        first = match_transfer(self.finance, topup.public_id, **match_values(reference=""))
        self.assertEqual(first.state, TopUpRequest.State.NEEDS_MATCHING)
        for field, value in (
            ("receiving_account", "another"),
            ("currency", "EUR"),
            ("institution", "unknown"),
        ):
            with self.subTest(field=field):
                review = topup.reviews.first()
                result = match_transfer(
                    self.finance,
                    topup.public_id,
                    previous_review_id=review.public_id,
                    **(match_values() | {field: value}),
                )
                self.assertEqual(result.state, TopUpRequest.State.NEEDS_MATCHING)
        self.assertFalse(VerifiedTransfer.objects.exists())

    def test_failure_after_ledger_rolls_back_verified_identity_and_notice(self):
        topup = self.case()
        match_transfer(self.finance, topup.public_id, **match_values())
        review_id = topup.reviews.first().public_id
        with patch("apps.notifications.services.Delivery.objects.create", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                approve_topup(self.finance, topup.public_id, review_id)
        topup.refresh_from_db()
        self.assertEqual(topup.state, TopUpRequest.State.MATCHED)
        self.assertTrue(topup.evidence.preservation_hold)
        for model in (VerifiedTransfer, FundingSource, LedgerEntry):
            self.assertFalse(model.objects.exists())
        approved = Event.objects.filter(kind="topup.approved")
        self.assertFalse(approved.exists())
        self.assertFalse(AuditEvent.objects.filter(action="topup.approved").exists())
        # Financial decisions only record work in PostgreSQL in this slice.
        with patch("kombu.Producer.publish", side_effect=OSError) as publish:
            approve_topup(self.finance, topup.public_id, review_id)
            publish.assert_not_called()
        self.assertEqual(
            Delivery.objects.filter(notification__event__in=approved.all()).count(), 1
        )
        reconcile_wallet(topup.wallet_id)

    def test_corrupt_proof_stops_approval_and_download(self):
        topup = self.case()
        match_transfer(self.finance, topup.public_id, **match_values())
        private_storage().save(topup.evidence.storage_key, ContentFile(b"unrelated bytes"))
        review_id = topup.reviews.first().public_id
        self.assertEqual(
            self.finance_action(topup, "approve", {"review_id": str(review_id)}).status_code,
            503,
        )
        self.assertFalse(VerifiedTransfer.objects.exists())
        proof = self.case_detail(topup, staff=True).json()["proof"]
        self.assertEqual(
            self.client.get(
                proof["download_url"],
                HTTP_X_FILE_REFERENCE=proof["download_reference"],
            ).status_code,
            503,
        )

    def test_reject_records_one_reason_and_notice_without_credit(self):
        topup = self.case()
        for _ in range(2):
            result = self.finance_action(topup, "reject", {"reason": "No matching test transfer"})
            self.assertEqual(result.status_code, 200)
        self.assertEqual(Event.objects.filter(kind="topup.rejected").count(), 1)
        self.assertFalse(FundingSource.objects.exists())
        self.assertFalse(LedgerEntry.objects.exists())
        self.as_user(self.owner)
        self.assertEqual(
            self.case_detail(topup).json()["rejection_reason"], "No matching test transfer"
        )

    def test_correction_keeps_other_sources_and_holds_with_separate_remainder(self):
        first = self.approved(amount=10000)
        second = self.approved(amount=8000, reference="000072")
        hold = create_hold(first.wallet_id, self.owner, Hold.Kind.DEPOSIT, uuid4(), 12000)
        release_hold(first.wallet_id, self.owner, hold.id, uuid4(), 2000)
        for _ in range(2):
            corrected = correct_topup(self.finance, first.public_id, "Wrong test transfer")
        self.assertEqual(corrected.correction.reversed_minor, 2000)
        self.assertEqual(corrected.correction.remainder_minor, 8000)
        self.assertEqual(FundingSource.objects.get(transfer__topup=second).available_minor, 6000)
        self.assertEqual(LedgerEntry.objects.filter(kind="topup_correction").count(), 1)
        self.assertEqual(Event.objects.filter(kind="topup.corrected").count(), 1)
        self.assertTrue(corrected.evidence.preservation_hold)
        self.assertEqual(corrected.verified_transfer.canonical_reference, "000071")
        reconcile_wallet(first.wallet_id)

    def test_correction_preview_zero_records_remainder_without_debiting_other_funds(self):
        first = self.approved(amount=10000)
        second = self.approved(amount=8000, reference="000072")
        create_hold(first.wallet_id, self.owner, Hold.Kind.DEPOSIT, uuid4(), 10000)
        path = f"{API}/staff/topups/{first.public_id}/correction-preview/"
        self.as_user(self.owner)
        self.assertEqual(self.client.get(path).status_code, 403)
        self.as_user(self.finance)
        self.assertEqual(self.client.get(path).json(), {
            "deductible_minor": "0", "held_minor": "10000", "remainder_minor": "10000",
        })
        body = {"expected_deductible_minor": "0", "reason": "Incorrect original credit"}
        correction = self.finance_action(first, "correct", body)
        self.assertEqual(correction.status_code, 200, correction.data)
        self.assertEqual(correction.json()["reversed_minor"], "0")
        self.assertEqual(correction.json()["correction_remainder_minor"], "10000")
        self.assertFalse(LedgerEntry.objects.filter(kind="topup_correction").exists())
        self.assertEqual(FundingSource.objects.get(transfer__topup=second).available_minor, 8000)
        first.wallet.refresh_from_db()
        self.assertEqual(first.wallet.held_minor, 10000)
        reconcile_wallet(first.wallet_id)

    def test_correction_requires_a_fresh_confirmation_when_preview_amount_changes(self):
        topup = self.approved(amount=10000)
        self.as_user(self.finance)
        path = f"{API}/staff/topups/{topup.public_id}/correction-preview/"
        before = self.client.get(path).json()
        self.assertEqual(before["deductible_minor"], "10000")
        create_hold(topup.wallet_id, self.owner, Hold.Kind.DEPOSIT, uuid4(), 3000)
        body = {"expected_deductible_minor": before["deductible_minor"], "reason": "Wrong credit"}
        stale = self.finance_action(topup, "correct", body)
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()["code"], "topup_correction_changed")
        self.assertFalse(LedgerEntry.objects.filter(kind="topup_correction").exists())
        after = self.client.get(path).json()
        self.assertEqual(after, {
            "deductible_minor": "7000", "held_minor": "3000", "remainder_minor": "3000",
        })
        body["expected_deductible_minor"] = after["deductible_minor"]
        for _ in range(2):
            result = self.finance_action(topup, "correct", body)
            self.assertEqual(result.status_code, 200, result.data)
            self.assertEqual(result.json()["reversed_minor"], "7000")
        self.assertEqual(LedgerEntry.objects.filter(kind="topup_correction").count(), 1)
        reconcile_wallet(topup.wallet_id)

    def test_release_replays_but_cannot_exceed_the_original_hold(self):
        first = self.approved(amount=100)
        second = self.approved(amount=80, reference="000072")
        subject_ref = uuid4()
        hold = create_hold(first.wallet_id, self.owner, Hold.Kind.DEPOSIT, subject_ref, 120)
        self.assertEqual(
            create_hold(first.wallet_id, self.owner, Hold.Kind.DEPOSIT, subject_ref, 120),
            hold,
        )
        operation = uuid4()
        movement = release_hold(first.wallet_id, self.owner, hold.id, operation, 110)
        self.assertEqual(
            release_hold(first.wallet_id, self.owner, hold.id, operation, 110), movement
        )
        with self.assertRaises(MoneyConflict):
            release_hold(first.wallet_id, self.owner, hold.id, uuid4(), 11)
        with self.assertRaises(MoneyConflict):
            release_hold(first.wallet_id, self.owner, hold.id, operation, 1)
        self.assertEqual(FundingSource.objects.get(transfer__topup=first).available_minor, 100)
        self.assertEqual(FundingSource.objects.get(transfer__topup=second).held_minor, 10)
        reconcile_wallet(first.wallet_id)

    def test_hold_primitives_refuse_another_wallet(self):
        topup = self.approved()
        hold = create_hold(topup.wallet_id, self.owner, Hold.Kind.DEPOSIT, uuid4(), 1000)
        with self.assertRaises(NotFound):
            create_hold(topup.wallet_id, self.other, Hold.Kind.DEPOSIT, uuid4(), 1000)
        with self.assertRaises(NotFound):
            release_hold(topup.wallet_id, self.other, hold.pk, uuid4(), 1000)
        self.assertEqual(topup.wallet.holds.count(), 1)
        hold.refresh_from_db()
        self.assertEqual(hold.remaining_minor, 1000)
        reconcile_wallet(topup.wallet_id)

    def test_reconciliation_detects_a_shift_between_sources_with_the_same_wallet_total(self):
        first = self.approved(amount=100)
        second = self.approved(amount=80, reference="000072")
        FundingSource.objects.filter(transfer__topup=first).update(available_minor=101)
        FundingSource.objects.filter(transfer__topup=second).update(available_minor=79)
        with self.assertRaises(LedgerBalanceError):
            reconcile_wallet(first.wallet_id)

    def test_paginated_topup_reads_keep_a_fixed_query_count(self):
        topup = self.approved()
        self.as_user(self.owner)
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get(f"{API}/topups/").json()["count"], 1)
        for index in range(4):
            self.case(reference=f"00008{index}")
        with self.assertNumQueries(2):
            self.assertEqual(self.client.get(f"{API}/topups/").json()["count"], 5)
        self.as_user(self.finance)
        with self.assertNumQueries(3):
            queue = self.client.get(f"{API}/staff/topups/").json()
        self.assertEqual(queue["count"], 5)
        self.assertNotIn("customer_email", queue["results"][0])
        self.assertEqual(self.case_detail(topup, staff=True).status_code, 200)

    def test_linked_retention_starts_at_final_review_and_preserves_identity(self):
        topup = self.approved()
        self.as_user(self.owner)
        proof = self.case_detail(topup).json()["proof"]
        evidence = topup.evidence
        self.assertEqual(evidence.retained_until - topup.closed_at, timedelta(days=30))
        self.assertFalse(cleanup_file(evidence.pk))
        before_correction = topup.closed_at
        topup = correct_topup(self.finance, topup.public_id, "Synthetic correction")
        self.assertGreaterEqual(topup.closed_at, before_correction)
        now = timezone.now()
        FileObject.objects.filter(pk=evidence.pk).update(
            expires_at=now - timedelta(days=31),
            retained_until=now - timedelta(seconds=1),
        )
        self.assertTrue(cleanup_file(evidence.pk))
        evidence.refresh_from_db()
        self.assertEqual(evidence.state, FileObject.State.PURGED)
        self.assertFalse(private_storage().exists(evidence.storage_key))
        self.assertTrue(VerifiedTransfer.objects.filter(topup=topup).exists())
        self.assertEqual(
            self.client.get(
                proof["download_url"],
                HTTP_X_FILE_REFERENCE=proof["download_reference"],
            ).status_code,
            404,
        )

    def test_open_matching_holds_proof_after_unlinked_grace(self):
        topup = self.case()
        match_transfer(self.finance, topup.public_id, **match_values(reference=""))
        FileObject.objects.filter(pk=topup.evidence_id).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.assertFalse(cleanup_file(topup.evidence_id))
        self.assertTrue(private_storage().exists(topup.evidence.storage_key))

    def test_proof_normalization_decodes_and_preserves_resolution_without_exif(self):
        exif = Image.Exif()
        exif[0x010F] = "private fixture"
        for format in ("JPEG", "PNG", "WEBP"):
            with self.subTest(format=format):
                proof = self.proof(format=format, size=(1000, 800), exif=exif)
                with private_storage().open(proof.storage_key) as data:
                    image = Image.open(BytesIO(data.read()))
                    self.assertEqual(image.format, "PNG")
                    self.assertEqual(image.size, (1000, 800))
                    self.assertFalse(image.getexif())
                self.assertFalse(private_storage().exists(proof.source_key))

    def test_transfer_proof_limits_and_rejected_cleanup(self):
        self.as_user(self.owner)
        response = self.client.post(
            f"{API}/files/",
            {
                "purpose": "transfer_proof",
                "file": SimpleUploadedFile("large.png", b"x" * (5 * 1024 * 1024 + 1)),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 413)
        bad_bytes = BytesIO()
        Image.new("RGB", (5000, 4001), "white").save(bad_bytes, format="PNG")
        animated = BytesIO()
        Image.new("RGB", (10, 10), "white").save(
            animated,
            format="PNG",
            save_all=True,
            append_images=[Image.new("RGB", (10, 10))],
        )
        for payload in (b"%PDF not an image", bad_bytes.getvalue(), animated.getvalue()):
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(
                    f"{API}/files/",
                    {
                        "purpose": "transfer_proof",
                        "file": SimpleUploadedFile("fake.png", payload),
                    },
                    format="multipart",
                )
            self.assertEqual(response.status_code, 202)
            item = FileObject.objects.get(public_id=response.json()["id"])
            self.assertEqual(item.state, FileObject.State.REJECTED)
            self.assertEqual(self.client.get(f"{API}/files/{item.public_id}/").status_code, 422)
            self.assertFalse(cleanup_file(item.pk))
            FileObject.objects.filter(pk=item.pk).update(expires_at=timezone.now())
            self.assertTrue(cleanup_file(item.pk))
            self.assertFalse(private_storage().exists(item.source_key))
