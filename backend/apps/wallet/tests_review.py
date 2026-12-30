from datetime import timedelta
from tempfile import TemporaryDirectory

from django.core.cache import cache
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APITestCase

from apps.notifications.models import Event

from .models import LedgerEntry, TopUpRequest, VerifiedTransfer
from .test_fixtures import account, match_values, set_operating, upload_proof


@override_settings(DEMO_MODE=True)
class TopUpReviewTests(APITestCase):
    def setUp(self):
        cache.clear()
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        storage = override_settings(PRIVATE_MEDIA_ROOT=temporary.name)
        storage.enable()
        self.addCleanup(storage.disable)
        self.owner = account("review-owner")
        self.finance = account("review-finance", "finance")
        set_operating(self.finance, True)
        self.client.force_authenticate(self.owner)
        with self.captureOnCommitCallbacks(execute=True):
            proof = upload_proof(self.owner)
        self.body = {
            "evidence_id": str(proof.public_id),
            "requested_minor": "12500",
            "submitted_reference": "000071",
        }

    def test_submission_replay_recovers_committed_result_after_gate_closes(self):
        first = self.client.post("/api/v1/topups/", self.body, format="json")
        self.assertEqual(first.status_code, 201, first.data)
        set_operating(self.finance, False)

        replay = self.client.post("/api/v1/topups/", self.body, format="json")

        self.assertEqual(replay.status_code, 200, replay.data)
        self.assertEqual(replay.data["id"], first.data["id"])
        self.assertEqual(TopUpRequest.objects.count(), 1)
        self.assertFalse(LedgerEntry.objects.exists())
        self.assertEqual(Event.objects.filter(kind="topup.submitted").count(), 1)
        self.assertFalse(Event.objects.filter(kind="topup.approved").exists())

    def test_future_transfer_date_cannot_authorize_credit(self):
        submitted = self.client.post("/api/v1/topups/", self.body, format="json")
        self.assertEqual(submitted.status_code, 201, submitted.data)
        self.client.force_authenticate(self.finance)
        future = timezone.now().date() + timedelta(days=2)
        body = match_values(amount="12500") | {"transferred_on": future.isoformat()}

        match = self.client.post(
            f"/api/v1/staff/topups/{submitted.data['id']}/match/", body, format="json"
        )

        self.assertEqual(match.status_code, 400, match.data)
        topup = TopUpRequest.objects.get(public_id=submitted.data["id"])
        self.assertEqual(topup.state, TopUpRequest.State.SUBMITTED)
        self.assertFalse(topup.reviews.exists())
        self.assertFalse(VerifiedTransfer.objects.exists())
        self.assertFalse(LedgerEntry.objects.exists())
