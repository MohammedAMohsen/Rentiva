from uuid import uuid4

from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.rentals.booking_fixtures import fund_wallet

from .ledger import create_hold
from .models import FundingSource, Hold, RefundDestinationReview, RefundRequest
from .refund_destinations import verify_refund_destination
from .refund_fixtures import refund_source
from .refund_processing import start_refund_part
from .test_fixtures import account

CUSTOMER = "/api/v1/refund-destination-reviews/"
STAFF = "/api/v1/staff/refund-destination-reviews/"
REFUNDS = "/api/v1/refunds/"


@override_settings(ISOLATED_REFUNDS=True)
class DestinationReviewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("destination-owner")
        self.other = account("destination-other")
        self.finance = account("destination-finance", "finance")
        self.operations = account("destination-operations", "operations")
        self.wallet = fund_wallet(self.owner, self.finance, 200)
        self.source = FundingSource.objects.get(wallet=self.wallet)
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def request_review(self, amount="120"):
        return self.client.post(CUSTOMER, {"amount_minor": amount}, format="json")

    def authorization_preview(self, amount="120"):
        response = self.client.post(REFUNDS + "preview/", {"amount_minor": amount}, format="json")
        self.assertEqual(response.data["state"], "needs_review")
        return response.data["authorization_preview_id"]

    def authorize(self, preview):
        return self.client.post(CUSTOMER + "authorize/", {"preview_id": preview}, format="json")

    def verify_destination(self):
        self.client.force_authenticate(self.finance)
        result = self.client.post(
            f"/api/v1/staff/refund-sources/{self.source.pk}/destination/",
            {
                "transfer_reference": self.source.transfer.canonical_reference,
                "payer_reference": "verified-original-payer",
                "account": "test-original",
                "verification_reference": "destination-trace",
                "reason": "Original synthetic payer route",
                "expected_version": 0,
            },
            format="json",
        )
        self.assertEqual(result.status_code, 200, result.data)

    def test_original_funding_authorization_reserves_once_after_verification(self):
        preview = self.authorization_preview()
        parallel_preview = self.authorization_preview()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.authorize(preview).status_code, 404)
        self.client.force_authenticate(self.owner)
        initial = self.authorize(preview)
        self.assertEqual(initial.status_code, 201, initial.data)
        self.assertTrue(initial.data["authorized"])
        self.assertEqual(initial.data["state"], "needs_review")
        self.assertFalse(Hold.objects.exists())
        self.assertEqual(self.authorize(parallel_preview).data["id"], initial.data["id"])
        self.verify_destination()
        self.verify_destination()

        self.client.force_authenticate(self.owner)
        for repeated in (preview, parallel_preview):
            result = self.authorize(repeated)
            self.assertEqual(result.data["state"], "refund_requested")
            self.assertEqual(result.data["id"], initial.data["id"])
            self.assertEqual(result.data["refund_id"], str(RefundRequest.objects.get().pk))
        self.assertEqual(Hold.objects.count(), 1)
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (80, 120))

    def test_new_verified_account_requires_an_explicit_confirmation(self):
        known, destination = refund_source(self.owner, self.finance, 80, "known-source")
        review_id = self.authorize(self.authorization_preview()).data["id"]
        verify_refund_destination(
            self.finance, known.pk, transfer_reference=known.transfer.canonical_reference,
            payer_reference=destination.payee.payer_reference,
            account="test-known-replacement", verification_reference="known-replacement",
            reason="Verified a different account", expected_version=destination.version,
        )
        self.verify_destination()
        self.assertFalse(RefundRequest.objects.exists())
        self.assertFalse(Hold.objects.exists())
        self.client.force_authenticate(self.owner)
        current = self.client.get(f"{CUSTOMER}{review_id}/").data
        self.assertEqual(current["state"], "destination_changed")
        fresh = self.client.post(REFUNDS + "preview/", {"amount_minor": "120"}, format="json")
        confirmation = self.client.post(
            REFUNDS, {"preview_id": fresh.data["preview_id"]}, format="json",
            HTTP_IDEMPOTENCY_KEY="confirm-new-destination",
        )
        self.assertEqual(confirmation.status_code, 201, confirmation.data)
        current = self.client.get(f"{CUSTOMER}{review_id}/").data
        self.assertEqual(current["refund_id"], confirmation.data["id"])

    def test_source_shortfall_does_not_switch_to_another_source_or_reduce_amount(self):
        review = self.authorize(self.authorization_preview())
        create_hold(self.wallet.pk, self.owner, Hold.Kind.DEPOSIT, uuid4(), 140)
        refund_source(self.owner, self.finance, 120, "other-verified-source")
        self.verify_destination()
        self.client.force_authenticate(self.owner)
        result = self.client.get(f"{CUSTOMER}{review.data['id']}/")
        self.assertEqual(result.data["state"], "balance_changed")
        self.assertEqual(result.data["amount_minor"], "120")
        self.assertFalse(RefundRequest.objects.exists())
        self.assertFalse(Hold.objects.filter(kind=Hold.Kind.EXTERNAL_REFUND).exists())

    def test_more_evidence_for_the_same_account_does_not_require_new_consent(self):
        review = self.authorize(self.authorization_preview())
        self.verify_destination()
        refund = RefundRequest.objects.get()
        part = refund.parts.get()
        verify_refund_destination(
            self.finance, self.source.pk,
            transfer_reference=self.source.transfer.canonical_reference,
            payer_reference="verified-original-payer", account="test-original",
            verification_reference="updated-proof", reason="Updated the evidence",
            expected_version=1,
        )
        part.refresh_from_db()
        self.assertEqual(part.state, "requested")
        attempt = start_refund_part(self.finance, "start-same-account", part.pk).attempt
        self.assertEqual(attempt.destination_id, part.destination_id)
        self.assertEqual(review.data["state"], "needs_review")

    def test_old_authorization_cannot_duplicate_a_confirmed_ready_refund(self):
        snapshot = self.authorization_preview()
        self.verify_destination()
        self.client.force_authenticate(self.owner)
        ready = self.client.post(REFUNDS + "preview/", {"amount_minor": "120"}, format="json")
        result = self.client.post(
            REFUNDS, {"preview_id": ready.data["preview_id"]}, format="json",
            HTTP_IDEMPOTENCY_KEY="ordinary-before-authorization",
        )
        self.assertEqual(result.status_code, 201, result.data)
        stale = self.authorize(snapshot)
        self.assertEqual(stale.status_code, 409, stale.data)
        self.assertEqual(stale.data["code"], "refund_already_requested")
        self.assertEqual(RefundRequest.objects.count(), 1)

    def test_ready_confirmation_open_during_verification_returns_the_existing_refund(self):
        self.authorize(self.authorization_preview("200"))
        refund_source(self.owner, self.finance, 200, "new-verified")
        ready = self.client.post(REFUNDS + "preview/", {"amount_minor": "200"}, format="json")
        self.verify_destination()
        self.client.force_authenticate(self.owner)
        result = self.client.post(
            REFUNDS, {"preview_id": ready.data["preview_id"]}, format="json",
            HTTP_IDEMPOTENCY_KEY="ordinary-after-authorization",
        )
        self.assertEqual(result.status_code, 200, result.data)
        self.assertEqual(result.data["id"], str(RefundRequest.objects.get().pk))
        self.assertEqual(Hold.objects.count(), 1)

    def test_review_handoff_waits_for_customer_confirmation(self):
        preview = self.client.post(REFUNDS + "preview/", {"amount_minor": "120"}, format="json")
        self.assertEqual(preview.data["state"], "needs_review")

        initial = self.request_review()
        repeated = self.request_review()
        self.assertEqual(initial.status_code, 201, initial.data)
        self.assertEqual(repeated.status_code, 200)
        review_id = initial.data["id"]
        self.assertEqual(repeated.data["id"], review_id)
        self.assertEqual(initial.data["state"], "needs_review")
        self.assertEqual(self.client.get(CUSTOMER).data["count"], 1)
        self.assertFalse(Hold.objects.exists())
        self.assertFalse(RefundRequest.objects.exists())
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (200, 0))

        self.client.force_authenticate(self.finance)
        queue = self.client.get(STAFF).data["results"]
        self.assertEqual(queue[0]["id"], review_id)
        self.assertEqual(queue[0]["customer_email"], self.owner.email)
        detail = self.client.get(f"{STAFF}{review_id}/")
        self.assertEqual([row["source_id"] for row in detail.data["sources"]], [self.source.pk])
        self.assertEqual(
            detail.data["sources"][0]["topup_id"], str(self.source.transfer.topup.public_id)
        )
        self.verify_destination()
        self.assertEqual(self.client.get(STAFF).data["count"], 0)

        self.client.force_authenticate(self.owner)
        self.assertEqual(self.client.get(f"{CUSTOMER}{review_id}/").data["state"], "ready")
        self.assertFalse(Hold.objects.exists())
        preview = self.client.post(REFUNDS + "preview/", {"amount_minor": "120"}, format="json")
        self.assertEqual(preview.data["state"], "ready")
        self.assertEqual(preview.data["parts"][0]["masked_destination"], "••••inal")
        confirmed = self.client.post(
            REFUNDS,
            {"preview_id": preview.data["preview_id"]},
            format="json",
            HTTP_IDEMPOTENCY_KEY="refund-after-verification",
        )
        self.assertEqual(confirmed.status_code, 201)
        review = self.client.get(f"{CUSTOMER}{review_id}/").data
        self.assertEqual(review["state"], "refund_requested")
        self.assertEqual(review["refund_id"], confirmed.data["id"])
        self.wallet.refresh_from_db()
        self.assertEqual((self.wallet.available_minor, self.wallet.held_minor), (80, 120))

    def test_review_privacy_roles_and_valid_amount(self):
        self.assertEqual(self.request_review("201").status_code, 409)
        self.assertFalse(RefundDestinationReview.objects.exists())
        review = self.request_review()
        path = f"{CUSTOMER}{review.data['id']}/"
        self.assertNotIn("sources", review.data)
        self.assertNotIn("customer_email", review.data)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(self.client.get(CUSTOMER).data["count"], 0)
        self.assertEqual(self.client.get(STAFF).status_code, 403)
        self.client.force_authenticate(self.operations)
        self.assertEqual(self.client.get(STAFF).status_code, 403)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.get(STAFF).status_code, 401)

    def test_queue_uses_current_balance_and_verified_sources(self):
        refund_source(self.owner, self.finance, 100, "usable")
        self.assertEqual(self.request_review("100").data["code"], "refund_review_ready")
        review = self.request_review("250").data
        preview = self.client.post(REFUNDS + "preview/", {"amount_minor": "100"}, format="json")
        self.client.post(
            REFUNDS, {"preview_id": preview.data["preview_id"]},
            format="json", HTTP_IDEMPOTENCY_KEY="reduce-available",
        )
        self.assertEqual(
            self.client.get(f"{CUSTOMER}{review['id']}/").data["state"], "balance_changed"
        )
        self.client.force_authenticate(self.finance)
        self.assertEqual(self.client.get(STAFF).data["count"], 0)
