from datetime import timedelta
from unittest.mock import patch

from django.conf import settings
from django.core import mail
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User
from apps.support.services import (
    acknowledge_messages,
    assign_conversation,
    create_conversation,
    send_message,
    update_preference,
)
from apps.wallet.test_fixtures import account

from .channels import ChannelResult
from .dispatch import dispatch_delivery
from .models import Delivery, DeliveryAttempt, SecurityMessage
from .security import record_security


@override_settings(ISOLATED_NOTIFICATIONS=True)
class SecuritySupportTests(TestCase):
    def setUp(self):
        self.owner = account("delivery-support-owner")
        self.agent = account("delivery-support-agent", "support")
        self.manager = account("delivery-support-manager", "support.assign")

    def reply(self, *, important=False):
        conversation = create_conversation(self.owner)
        assign_conversation(self.manager, conversation.pk, self.agent.pk)
        message, _ = send_message(
            self.agent, conversation.pk, "reply-1", "PRIVATE SUPPORT BODY", important=important
        )
        delivery = Delivery.objects.get(notification__event__occurrence_ref=message.pk)
        Delivery.objects.filter(pk=delivery.pk).update(due_at=timezone.now())
        delivery.refresh_from_db()
        return conversation, message, delivery

    def test_support_preference_and_actual_display_are_rechecked(self):
        for enabled, displayed, notice_read, expected in (
            (False, False, False, "suppressed"),
            (True, True, False, "suppressed"),
            (True, False, True, "accepted"),
        ):
            with self.subTest(enabled=enabled, displayed=displayed, notice_read=notice_read):
                update_preference(self.owner, enabled)
                conversation, message, delivery = self.reply(important=True)
                if displayed:
                    acknowledge_messages(self.owner, conversation.pk, [message.pk])
                if notice_read:
                    type(delivery.notification).objects.filter(pk=delivery.notification_id).update(
                        read_at=timezone.now()
                    )
                dispatch_delivery(delivery.pk)
                delivery.refresh_from_db()
                self.assertEqual(delivery.state, expected)
        self.assertEqual(len(mail.outbox), 1)
        self.assertNotIn("PRIVATE SUPPORT BODY", mail.outbox[0].body)

    def test_due_nearby_replies_group_once_and_keep_independent_inbox_items(self):
        update_preference(self.owner, True)
        conversation, _, first = self.reply()
        second, _ = send_message(self.agent, conversation.pk, "reply-2", "SECOND PRIVATE BODY")
        Delivery.objects.filter(notification__event__occurrence_ref=second.pk).update(
            due_at=timezone.now()
        )
        dispatch_delivery(first.pk)
        other = Delivery.objects.get(notification__event__occurrence_ref=second.pk)
        dispatch_delivery(other.pk)
        self.assertEqual(other.state, "grouped")
        self.assertEqual(other.grouped_into_id, first.pk)
        self.assertEqual(DeliveryAttempt.objects.count(), 1)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(conversation.messages.count(), 2)
        self.assertEqual(Delivery.objects.count(), 2)

    def test_grouping_query_count_does_not_grow_with_unseen_replies(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        update_preference(self.owner, True)
        counts = []
        for size in (1, 20):
            conversation = create_conversation(self.owner)
            assign_conversation(self.manager, conversation.pk, self.agent.pk)
            for index in range(size):
                send_message(
                    self.agent, conversation.pk, f"query-{index}", "Unseen reply", important=True
                )
            delivery = Delivery.objects.filter(
                notification__event__resource_ref=conversation.pk
            ).first()
            with CaptureQueriesContext(connection) as captured:
                dispatch_delivery(delivery.pk)
            counts.append(len(captured))
            self.assertEqual(Delivery.objects.filter(grouped_into=delivery).count(), size - 1)
        self.assertGreater(counts[0], 0)
        self.assertEqual(counts[1], counts[0])

    def test_stale_preference_after_known_failure_suppresses_remaining_attempts(self):
        update_preference(self.owner, True)
        _, _, delivery = self.reply()
        with patch(
            "apps.notifications.dispatch.send_message", return_value=ChannelResult("temporary")
        ):
            dispatch_delivery(delivery.pk)
        update_preference(self.owner, False)
        Delivery.objects.filter(pk=delivery.pk).update(available_at=timezone.now())
        dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()
        self.assertEqual((delivery.state, delivery.attempts), ("suppressed", 1))

    def test_expired_or_invalidated_security_tokens_never_start_an_attempt(self):
        delivery = record_security(self.owner.pk, "reset_password")
        expired = timezone.now() + timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT + 1)
        with patch("apps.notifications.dispatch.timezone.now", return_value=expired):
            dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()
        self.assertEqual((delivery.state, delivery.attempts), ("suppressed", 0))
        another = record_security(self.owner.pk, "reset_password")
        self.owner.set_password("ChangedSyntheticPassword!123")
        self.owner.save(update_fields=["password"])
        dispatch_delivery(another.pk)
        another.refresh_from_db()
        self.assertEqual(another.state, "suppressed")

    def test_security_payload_is_stable_across_a_proven_retry_without_stored_token(self):
        delivery = record_security(self.owner.pk, "reset_password")
        messages = []

        def fail_once(_, __, message):
            messages.append(message.body)
            return ChannelResult("temporary" if len(messages) == 1 else "accepted")

        with patch("apps.notifications.dispatch.send_message", side_effect=fail_once):
            dispatch_delivery(delivery.pk)
            delivery.refresh_from_db()
            with patch(
                "apps.notifications.dispatch.timezone.now", return_value=delivery.available_at
            ):
                dispatch_delivery(delivery.pk)
        self.assertEqual(messages[0], messages[1])
        self.assertEqual(delivery.history.count(), 2)
        self.assertNotIn("token", str(delivery.history.values().get(number=1)))
        self.assertNotIn("/reset-password/", str(SecurityMessage.objects.values().get()))

    def test_activation_and_new_address_confirmation_are_current_at_dispatch(self):
        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])
        delivery = record_security(self.owner.pk, "activation")
        User.objects.filter(pk=self.owner.pk).update(is_active=True)
        dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "suppressed")
        User.objects.filter(pk=self.owner.pk).update(
            pending_email="first@example.test", pending_email_set_at=timezone.now()
        )
        confirmation = record_security(self.owner.pk, "change_email")
        User.objects.filter(pk=self.owner.pk).update(pending_email="second@example.test")
        dispatch_delivery(confirmation.pk)
        confirmation.refresh_from_db()
        self.assertEqual(confirmation.state, "suppressed")

    def test_first_password_and_security_notice_roll_back_together(self):
        from rest_framework.test import APIClient

        self.owner.set_unusable_password()
        self.owner.save(update_fields=["password"])
        client = APIClient()
        client.force_authenticate(self.owner)
        with patch(
            "apps.notifications.security.record_security",
            side_effect=RuntimeError("Synthetic intent failure"),
        ):
            response = client.post(
                "/api/v1/auth/users/set-new-password/",
                {"new_password": "SyntheticFirstPassword!19"},
                format="json",
            )
        self.assertEqual(response.status_code, 500)
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.has_usable_password())
