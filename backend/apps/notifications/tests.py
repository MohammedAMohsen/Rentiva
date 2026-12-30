from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuditEvent, Profile, StaffAccess
from apps.wallet.test_fixtures import account

from .models import Delivery, DeliveryAttempt, Notification
from .services import record_result


@override_settings(DEMO_MODE=True)
class DeliveryTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("notice-owner")
        self.other = account("notice-other")
        self.reviewer = account("notice-reviewer", "notifications.review")
        self.staff = account("notice-staff", "support", "finance")
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def intent(self, owner=None):
        record_result("topup.approved", uuid4(), (owner or self.owner).pk)
        return Delivery.objects.latest("pk")

    def send(self, delivery):
        from .dispatch import dispatch_delivery

        return dispatch_delivery(delivery.pk)

    def test_owner_reads_counts_and_idempotent_receipt_are_isolated(self):
        own = self.intent()
        foreign = self.intent(self.other)
        self.assertEqual(self.client.get("/api/v1/notifications/unread/").data, {"unread": 1})
        self.assertEqual(self.client.get("/api/v1/notifications/").data["count"], 1)
        path = f"/api/v1/notifications/{own.notification_id}/read/"
        first = self.client.post(path).data["read_at"]
        self.assertEqual(self.client.post(path).data["read_at"], first)
        self.assertEqual(self.client.get("/api/v1/notifications/unread/").data, {"unread": 0})
        self.assertEqual(
            self.client.post(f"/api/v1/notifications/{foreign.notification_id}/read/").status_code,
            404,
        )
        self.client.force_authenticate(None)
        for route in ("notifications/", "notifications/unread/", "notifications/preferences/"):
            self.assertEqual(self.client.get("/api/v1/" + route).status_code, 401)

    def test_review_grant_has_metadata_only_and_is_rechecked(self):
        delivery = self.intent()
        self.client.force_authenticate(self.staff)
        path = "/api/v1/staff/deliveries/"
        self.assertEqual(self.client.get(path).status_code, 403)
        self.staff.is_staff = True
        self.staff.save()
        self.assertEqual(self.client.get(path).status_code, 403)
        self.client.force_authenticate(self.reviewer)
        response = self.client.get(path)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 1)
        self.assertNotIn(self.owner.email, str(response.data))
        self.assertNotIn("body", str(response.data))
        StaffAccess.objects.filter(user=self.reviewer).update(grants=[])
        self.assertEqual(self.client.get(f"{path}{delivery.pk}/").status_code, 403)

    def test_preferences_are_own_and_optional_optout_cannot_mute_service(self):
        response = self.client.patch(
            "/api/v1/notifications/preferences/",
            {
                "support_email": True,
                "recipient": self.other.pk,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            self.client.patch(
                "/api/v1/notifications/preferences/",
                {
                    "support_email": False,
                },
                format="json",
            ).status_code,
            200,
        )
        delivery = self.intent()
        self.send(delivery)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "accepted")
        self.assertEqual(len(mail.outbox), 1)
        self.assertTrue(
            AuditEvent.objects.filter(actor=self.owner, action="support.preference").exists()
        )

    def test_duplicate_send_and_arabic_fallback_have_one_acceptance(self):
        delivery = self.intent()
        self.send(delivery)
        self.send(delivery)
        self.assertEqual(DeliveryAttempt.objects.filter(delivery=delivery).count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn('dir="rtl"', mail.outbox[0].alternatives[0].content)
        self.assertIn("Rentiva", mail.outbox[0].subject)
        self.assertNotIn("proof", mail.outbox[0].body)

    def test_closed_identity_and_default_guard_suppress_external_send(self):
        delivery = self.intent()
        type(self.owner).objects.filter(pk=self.owner.pk).update(closed_at=timezone.now())
        self.send(delivery)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "suppressed")
        self.assertEqual(DeliveryAttempt.objects.count(), 0)
        self.assertEqual(Notification.objects.count(), 1)
        other = self.intent(self.other)
        with override_settings(DEMO_MODE=False, MONEY_EMAIL_ENABLED=False):
            self.send(other)
        self.assertFalse(DeliveryAttempt.objects.filter(delivery=other).exists())

    @override_settings(DEMO_SMTP=True, MONEY_EMAIL_ENABLED=False)
    def test_real_smtp_in_demo_mode_leaves_other_kinds_waiting(self):
        delivery = self.intent()
        self.send(delivery)
        delivery.refresh_from_db()
        self.assertEqual((delivery.state, delivery.attempts), ("pending", 0))
        # The next run without --smtp sends it.
        with override_settings(DEMO_SMTP=False):
            self.send(delivery)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "accepted")

    def test_known_temporary_failures_obey_all_five_gaps_and_six_cap(self):
        from .channels import ChannelResult

        delivery = self.intent()
        instant = timezone.now()
        for number, gap in enumerate((60, 300, 900, 3600, 21600, None), 1):
            with (
                patch("apps.notifications.dispatch.timezone.now", return_value=instant),
                patch(
                    "apps.notifications.dispatch.send_message",
                    return_value=ChannelResult("temporary", f"rejected-{number}"),
                ),
            ):
                self.send(delivery)
            delivery.refresh_from_db()
            self.assertEqual(delivery.attempts, number)
            if gap:
                self.assertEqual(delivery.available_at, instant + timedelta(seconds=gap))
                self.send(delivery)
                self.assertEqual(DeliveryAttempt.objects.count(), number)
                instant = delivery.available_at
            else:
                self.assertEqual(delivery.state, "needs_review")
        self.send(delivery)
        self.assertEqual(DeliveryAttempt.objects.count(), 6)

    def test_timeout_and_lost_acceptance_never_blindly_resend(self):
        from .dispatch import reconcile_delivery, scan_deliveries
        from .local_provider import acceptance_count, configure

        with TemporaryDirectory() as folder, override_settings(NOTIFICATION_FAKE_ROOT=folder):
            delivery = self.intent()
            configure(delivery.logical_key, "accept_lost")
            self.send(delivery)
            delivery.refresh_from_db()
            self.assertEqual(delivery.state, "unknown")
            self.send(delivery)
            self.assertEqual(acceptance_count(delivery.logical_key), 1)
            reconcile_delivery(delivery.pk)
            delivery.refresh_from_db()
            self.assertEqual(delivery.state, "accepted")
            self.assertEqual(delivery.attempts, 1)
            self.assertEqual(acceptance_count(delivery.logical_key), 1)
            self.assertEqual(DeliveryAttempt.objects.get(delivery=delivery).outcome, "accepted")
            with patch("apps.notifications.dispatch.publish_delivery", side_effect=OSError):
                scan_deliveries()

    def test_unknown_without_matching_and_manual_not_found_are_not_retry_proof(self):
        from .dispatch import reconcile_delivery
        from .local_provider import configure

        with TemporaryDirectory() as folder, override_settings(NOTIFICATION_FAKE_ROOT=folder):
            delivery = self.intent()
            configure(delivery.logical_key, "unavailable", matching=False)
            self.send(delivery)
            reconcile_delivery(delivery.pk)
            delivery.refresh_from_db()
            self.assertEqual(delivery.state, "needs_review")
            self.client.force_authenticate(self.reviewer)
            path = f"/api/v1/staff/deliveries/{delivery.pk}/match/"
            self.assertEqual(
                self.client.post(
                    path,
                    {
                        "attempt_id": str(delivery.history.get().pk),
                        "outcome": "not_found",
                        "reason": "No result",
                        "evidence": "lab:missing",
                    },
                    format="json",
                ).status_code,
                400,
            )
            self.assertEqual(
                self.client.post(
                    path,
                    {
                        "attempt_id": str(delivery.history.get().pk),
                        "outcome": "accepted",
                        "reason": "Verified provider record",
                        "evidence": "lab:record-1",
                    },
                    format="json",
                ).status_code,
                200,
            )
            delivery.refresh_from_db()
            self.assertEqual(delivery.state, "accepted")
            self.assertEqual(delivery.attempts, 1)

    def test_current_language_is_used_and_recipient_change_cannot_change_logical_payload(self):
        from .channels import ChannelResult

        delivery = self.intent()
        Profile.objects.filter(user=self.owner).update(preferred_language="en")
        with patch(
            "apps.notifications.dispatch.send_message", return_value=ChannelResult("temporary")
        ):
            self.send(delivery)
        type(self.owner).objects.filter(pk=self.owner.pk).update(email="changed@example.test")
        Delivery.objects.filter(pk=delivery.pk).update(available_at=timezone.now())
        self.send(delivery)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "needs_review")
        self.assertEqual(delivery.attempts, 1)

    def test_arabic_and_english_mail_share_the_approved_logo_and_authorized_link(self):
        from .branding import LOGO_ID

        for locale, direction, expected in (
            ("ar", "rtl", "اعتُمدت تعبئتك"),
            ("en", "ltr", "Your top-up was approved"),
        ):
            with self.subTest(locale=locale):
                Profile.objects.filter(user=self.owner).update(preferred_language=locale)
                delivery = self.intent()
                self.send(delivery)
                message = mail.outbox[-1]
                html = message.alternatives[0].content
                self.assertIn(f'dir="{direction}"', html)
                self.assertIn(expected, message.body)
                self.assertIn('alt="Rentiva" width="160"', html)
                self.assertIn(f"cid:{LOGO_ID}", html)
                self.assertTrue(any(
                    part["Content-ID"] == f"<{LOGO_ID}>" for part in message.message().walk()
                ))
                page = f"/account/wallet/topups/{delivery.notification.event.resource_ref}"
                self.assertIn(page, message.body)
                self.assertNotIn("/api/", message.body + html)
