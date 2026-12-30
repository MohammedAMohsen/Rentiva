from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import StaffAccess
from apps.wallet.test_fixtures import account

from .channels import ChannelResult
from .dispatch import (
    begin_send,
    claim_queue,
    dispatch_delivery,
    expire_attempt,
    finish_send,
    reconcile_delivery,
    scan_deliveries,
)
from .local_provider import acceptance_count, configure
from .models import Delivery, DeliveryAttempt, Event, Notification
from .review import match_delivery


@override_settings(DEMO_MODE=True)
class RecoveryTests(TestCase):
    def setUp(self):
        self.owner = account("recovery-owner")
        self.reviewer = account("recovery-reviewer", "notifications.review")
        event = Event.objects.create(kind="topup.approved", resource_ref=uuid4())
        notice = Notification.objects.create(event=event, recipient=self.owner)
        self.delivery = Delivery.objects.create(
            notification=notice, channel="email", due_at=timezone.now()
        )

    def test_lost_enqueue_and_lost_queue_are_recovered_without_spending_channel_budget(self):
        def deliver(identifier, token):
            dispatch_delivery(identifier, token)

        with patch("apps.notifications.dispatch.publish_delivery", side_effect=OSError):
            scan_deliveries()
        self.delivery.refresh_from_db()
        self.assertEqual((self.delivery.state, self.delivery.attempts), ("pending", 0))
        with patch("apps.notifications.dispatch.publish_delivery"):
            scan_deliveries()
        old_token = Delivery.objects.get(pk=self.delivery.pk).queue_token
        Delivery.objects.filter(pk=self.delivery.pk).update(
            lease_until=timezone.now() - timedelta(seconds=1)
        )
        with patch("apps.notifications.dispatch.publish_delivery", side_effect=deliver):
            scan_deliveries()
        dispatch_delivery(self.delivery.pk, str(old_token))
        self.delivery.refresh_from_db()
        self.assertEqual((self.delivery.state, self.delivery.attempts), ("accepted", 1))

    def test_broken_reminder_does_not_stop_the_mail_behind_it(self):
        with (
            override_settings(DEMO_MODE=True),
            patch("apps.notifications.reminders.due_reminders", return_value=[uuid4()]),
            patch("apps.notifications.dispatch.publish_delivery") as publish,
            self.assertLogs("apps.notifications", "ERROR"),
        ):
            scan_deliveries()
        publish.assert_called_once()

    def test_started_lease_expiry_is_unknown_and_not_permission_to_send_again(self):
        work = begin_send(self.delivery.pk)
        self.assertIsNotNone(work)
        expire_attempt(self.delivery.pk, work[1].lease_until)
        dispatch_delivery(self.delivery.pk)
        self.delivery.refresh_from_db()
        self.assertEqual((self.delivery.state, self.delivery.attempts), ("unknown", 1))
        self.assertIsNone(claim_queue(self.delivery.pk))
        # The original worker can report acceptance for the same numbered attempt.
        finish_send(self.delivery.pk, work[1].pk, ChannelResult("accepted", "original:accepted"))
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.state, "accepted")

    def test_manual_matching_needs_current_grant_evidence_and_the_same_attempt(self):
        from rest_framework.exceptions import PermissionDenied, ValidationError

        work = begin_send(self.delivery.pk)
        expire_attempt(self.delivery.pk, work[1].lease_until)
        values = dict(
            attempt_id=work[1].pk,
            outcome="temporary",
            reason="Definitive rejection record",
            evidence="local:rejected",
        )
        with self.assertRaises(ValidationError):
            match_delivery(self.reviewer, self.delivery.pk, **{**values, "evidence": ""})
        StaffAccess.objects.filter(user=self.reviewer).update(grants=[])
        with self.assertRaises(PermissionDenied):
            match_delivery(self.reviewer, self.delivery.pk, **values)
        StaffAccess.objects.filter(user=self.reviewer).update(grants=["notifications.review"])
        match_delivery(self.reviewer, self.delivery.pk, **values)
        self.delivery.refresh_from_db()
        self.assertEqual((self.delivery.state, self.delivery.attempts), ("pending", 1))
        dispatch_delivery(self.delivery.pk)
        self.assertEqual(DeliveryAttempt.objects.count(), 1)

    def test_obsolete_unknown_keeps_matching_obligation_without_retrying(self):
        with TemporaryDirectory() as folder, override_settings(NOTIFICATION_FAKE_ROOT=folder):
            configure(self.delivery.logical_key, "accept_lost")
            dispatch_delivery(self.delivery.pk)
            type(self.owner).objects.filter(pk=self.owner.pk).update(closed_at=timezone.now())
            reconcile_delivery(self.delivery.pk)
            self.delivery.refresh_from_db()
            self.assertEqual((self.delivery.state, self.delivery.attempts), ("accepted", 1))
            self.assertEqual(acceptance_count(self.delivery.logical_key), 1)

    def test_not_found_elapsed_time_and_permanent_rejection_never_create_a_retry(self):
        work = begin_send(self.delivery.pk)
        expire_attempt(self.delivery.pk, work[1].lease_until + timedelta(days=10))
        reconcile_delivery(self.delivery.pk)
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.state, "needs_review")
        self.assertEqual(DeliveryAttempt.objects.count(), 1)
        finish_send(self.delivery.pk, work[1].pk, ChannelResult("permanent", "rejected"))
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.state, "needs_review")
        self.assertEqual(self.delivery.history.get().outcome, "permanent")

    def test_unread_list_and_review_reads_keep_constant_query_counts(self):
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_authenticate(self.owner)
        with self.assertNumQueries(2):
            response = client.get("/api/v1/notifications/")
        self.assertEqual(response.status_code, 200)
        with self.assertNumQueries(1):
            self.assertEqual(client.get("/api/v1/notifications/unread/").data, {"unread": 1})
        for _ in range(20):
            event = Event.objects.create(kind="topup.approved", resource_ref=uuid4())
            Notification.objects.create(event=event, recipient=self.owner)
        with self.assertNumQueries(2):
            self.assertEqual(len(client.get("/api/v1/notifications/").data["results"]), 10)
        client.force_authenticate(self.reviewer)
        with self.assertNumQueries(3):
            self.assertEqual(client.get("/api/v1/staff/deliveries/").status_code, 200)
        with self.assertNumQueries(3):
            self.assertEqual(
                client.get(f"/api/v1/staff/deliveries/{self.delivery.pk}/").status_code, 200
            )
