from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from smtplib import (
    SMTPAuthenticationError,
    SMTPConnectError,
    SMTPDataError,
    SMTPServerDisconnected,
)
from threading import Event as ThreadEvent
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import uuid4

from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives
from django.db import connection, connections, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied
from rest_framework.test import APIClient

from apps.accounts.models import StaffAccess, User
from apps.accounts.services import change_user_email
from apps.wallet.test_fixtures import account


class SecurityIntentAtomicityReviewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("review11-security")
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def test_pending_address_rolls_back_if_security_intent_cannot_be_persisted(self):
        with patch(
            "apps.notifications.security.record_security",
            side_effect=RuntimeError("Synthetic durable-intent write failure"),
        ):
            with self.assertRaises(RuntimeError):
                change_user_email(self.owner, "review11-new@example.test")
        self.owner.refresh_from_db()
        self.assertIsNone(self.owner.pending_email)
        self.assertIsNone(self.owner.pending_email_set_at)

    def test_signup_rolls_back_if_activation_intent_cannot_be_persisted(self):
        with patch(
            "apps.accounts.djoser_services.record_security",
            side_effect=RuntimeError("Synthetic durable-intent write failure"),
        ):
            response = self.client.post(
                "/api/v1/auth/users/",
                {
                    "first_name": "Review",
                    "last_name": "Fixture",
                    "email": "review11-signup@example.test",
                    "password": "SyntheticReviewPassword!125",
                    "re_password": "SyntheticReviewPassword!125",
                },
                format="json",
            )
        self.assertEqual(response.status_code, 500)
        self.assertFalse(User.objects.filter(email="review11-signup@example.test").exists())

    def test_password_change_rolls_back_if_notice_intent_cannot_be_persisted(self):
        self.owner.set_password("SyntheticOldReviewPassword!125")
        self.owner.save(update_fields=["password"])
        with patch(
            "apps.accounts.djoser_services.record_security",
            side_effect=RuntimeError("Synthetic durable-intent write failure"),
        ):
            response = self.client.post(
                "/api/v1/auth/users/set_password/",
                {
                    "current_password": "SyntheticOldReviewPassword!125",
                    "new_password": "SyntheticNewReviewPassword!125",
                    "re_new_password": "SyntheticNewReviewPassword!125",
                },
                format="json",
            )
        self.assertEqual(response.status_code, 500)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password("SyntheticOldReviewPassword!125"))

    def test_password_reset_rolls_back_if_notice_intent_cannot_be_persisted(self):
        from apps.accounts.emails import build_user_token

        self.owner.set_password("SyntheticOldReviewPassword!125")
        self.owner.save(update_fields=["password"])
        uid, token = build_user_token(self.owner)
        with patch(
            "apps.accounts.djoser_services.record_security",
            side_effect=RuntimeError("Synthetic durable-intent write failure"),
        ):
            response = self.client.post(
                "/api/v1/auth/users/reset_password_confirm/",
                {
                    "uid": uid,
                    "token": token,
                    "new_password": "SyntheticNewReviewPassword!125",
                    "re_new_password": "SyntheticNewReviewPassword!125",
                },
                format="json",
            )
        self.assertEqual(response.status_code, 500)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password("SyntheticOldReviewPassword!125"))

    @override_settings(DEMO_MODE=True)
    def test_login_does_not_suppress_a_committed_password_changed_warning(self):
        from apps.notifications.dispatch import dispatch_delivery
        from apps.notifications.security import record_security

        delivery = record_security(self.owner.pk, "password_changed")
        User.objects.filter(pk=self.owner.pk).update(last_login=timezone.now())
        dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "accepted")

    @override_settings(
        DEMO_MODE=True,
        EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend",
        NOTIFICATION_FAKE_ROOT="",
    )
    def test_timeout_after_send_starts_stays_unknown_without_blind_retry(self):
        from apps.notifications.dispatch import dispatch_delivery
        from apps.notifications.security import record_security

        delivery = record_security(self.owner.pk, "reset_password")
        backend = Mock()
        backend.send_messages.side_effect = TimeoutError("Synthetic lost final SMTP response")
        with patch("apps.notifications.channels.get_connection", return_value=backend):
            dispatch_delivery(delivery.pk)
            dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()
        self.assertEqual((delivery.state, delivery.attempts), ("unknown", 1))
        self.assertEqual(backend.send_messages.call_count, 1)


@override_settings(DEMO_MODE=True)
class RecoveryBatchFairnessReviewTests(TestCase):
    def test_unmatched_backlog_does_not_starve_newer_unknowns(self):
        from apps.notifications.dispatch import scan_deliveries
        from apps.notifications.models import Delivery, Event, Notification

        owner = account("review11-backlog")
        instant = timezone.now()
        identifiers = []
        for _ in range(101):
            event = Event.objects.create(kind="topup.approved", resource_ref=uuid4())
            notice = Notification.objects.create(event=event, recipient=owner)
            delivery = Delivery.objects.create(
                notification=notice,
                channel="email",
                due_at=instant - timedelta(minutes=1),
                state="needs_review",
                outcome="unknown",
            )
            identifiers.append(delivery.pk)

        scheduled = []

        def record_scan(identifier):
            scheduled.append(identifier)
            Delivery.objects.filter(pk=identifier).update(reconciled_at=timezone.now())

        with patch("apps.notifications.dispatch.publish_reconciliation", side_effect=record_scan):
            with patch("apps.notifications.dispatch.timezone.now", return_value=instant):
                scan_deliveries()
            self.assertEqual(len(scheduled), 100)
            scheduled.clear()
            with patch(
                "apps.notifications.dispatch.timezone.now",
                return_value=instant + timedelta(seconds=60),
            ):
                scan_deliveries()
        self.assertIn(identifiers[-1], scheduled)


class ImmutablePayloadReviewTests(SimpleTestCase):
    def test_sender_is_part_of_the_immutable_message(self):
        from apps.notifications.content import message_digest

        first = EmailMultiAlternatives(
            "Synthetic notice", "Synthetic body", "first@example.test", ["owner@example.test"]
        )
        second = EmailMultiAlternatives(
            "Synthetic notice", "Synthetic body", "second@example.test", ["owner@example.test"]
        )
        self.assertNotEqual(message_digest(first), message_digest(second))


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.smtp.EmailBackend", NOTIFICATION_FAKE_ROOT=""
)
class SmtpOutcomeReviewTests(SimpleTestCase):
    def setUp(self):
        self.delivery = SimpleNamespace(
            notification=SimpleNamespace(event=SimpleNamespace(kind="security.reset_password"))
        )
        self.message = EmailMultiAlternatives(
            "Synthetic notice", "Synthetic body", "sender@example.test", ["owner@example.test"]
        )

    def test_a_refused_connection_or_password_says_nothing_about_the_message(self):
        from apps.notifications.channels import send_message

        expected = "temporary"
        for error in (
            SMTPConnectError(554, b"Synthetic permanent rejection"),
            SMTPAuthenticationError(454, b"Synthetic temporary auth failure"),
            SMTPAuthenticationError(535, b"Synthetic wrong password"),
        ):
            with self.subTest(code=error.smtp_code):
                backend = Mock()
                backend.open.side_effect = error
                with patch("apps.notifications.channels.get_connection", return_value=backend):
                    result = send_message(self.delivery, None, self.message)
                self.assertEqual(result.outcome, expected)
                backend.send_messages.assert_not_called()

    def test_explicit_data_rejections_are_definitive_nonacceptance(self):
        from apps.notifications.channels import send_message

        for code, expected in ((450, "temporary"), (550, "permanent")):
            with self.subTest(code=code):
                backend = Mock()
                backend.send_messages.side_effect = SMTPDataError(code, b"Synthetic rejection")
                with patch("apps.notifications.channels.get_connection", return_value=backend):
                    result = send_message(self.delivery, None, self.message)
                self.assertEqual(result.outcome, expected)

    def test_connection_cleanup_does_not_erase_proven_acceptance_or_rejection(self):
        from apps.notifications.channels import send_message

        for send_error, expected in (
            (None, "accepted"),
            (SMTPDataError(450, b"Synthetic rejection"), "temporary"),
            (SMTPDataError(550, b"Synthetic rejection"), "permanent"),
        ):
            with self.subTest(expected=expected):
                backend = Mock()
                backend.send_messages.return_value = 1
                backend.send_messages.side_effect = send_error
                backend.close.side_effect = SMTPServerDisconnected("Synthetic close failure")
                with patch("apps.notifications.channels.get_connection", return_value=backend):
                    result = send_message(self.delivery, None, self.message)
                self.assertEqual(result.outcome, expected)


@override_settings(DEMO_MODE=True)
class RefundNotificationLinkReviewTests(TestCase):
    def test_part_outcome_opens_the_owner_refund_and_rechecks_resource_access(self):
        from apps.notifications.links import page_path
        from apps.notifications.models import Notification
        from apps.wallet.refund_fixtures import refund_source
        from apps.wallet.refund_processing import report_refund_part, start_refund_part
        from apps.wallet.refunds import preview_refund, request_refund

        cache.clear()
        owner = account("review11-refund-owner")
        other = account("review11-refund-other")
        finance = account("review11-refund-finance", "finance")
        refund_source(owner, finance, 1000, "review11-refund")
        preview = preview_refund(owner, 400)
        refund, _ = request_refund(owner, "review11-request", preview["preview_id"])
        part = refund.parts.get()
        start_refund_part(finance, "review11-start", part.pk)
        report_refund_part(finance, "review11-sent", part.pk, "sent")
        notice = Notification.objects.select_related("event").get(event__kind="refund.sent")
        self.assertEqual(page_path(notice.event), f"/account/wallet/refunds/{refund.pk}")
        path = f"/api/v1/refunds/{refund.pk}/"
        client = APIClient()
        client.force_authenticate(owner)
        self.assertEqual(client.get(path).status_code, 200)
        client.force_authenticate(other)
        self.assertEqual(client.get(path).status_code, 404)


@override_settings(DEMO_MODE=True)
class SupportGroupingQueriesReviewTests(TestCase):
    def test_grouping_and_display_rechecks_keep_constant_queries_for_one_or_twenty_replies(self):
        from django.test.utils import CaptureQueriesContext

        from apps.notifications.dispatch import begin_send
        from apps.notifications.eligibility import eligible
        from apps.notifications.models import Delivery, DeliveryAttempt, Notification
        from apps.support.services import (
            acknowledge_messages,
            assign_conversation,
            create_conversation,
            send_message,
            update_preference,
        )

        owner = account("review11-group-owner")
        agent = account("review11-group-agent", "support")
        manager = account("review11-group-manager", "support.assign")
        update_preference(owner, True)
        send_queries, display_queries = [], []
        for size in (1, 20):
            conversation = create_conversation(owner)
            assign_conversation(manager, conversation.pk, agent.pk)
            messages = [
                send_message(agent, conversation.pk, f"review-group-{i}", "Synthetic reply")[0]
                for i in range(size)
            ]
            deliveries = Delivery.objects.filter(
                notification__event__resource_ref=conversation.pk
            )
            deliveries.update(due_at=timezone.now())
            first = deliveries.order_by("pk").first()
            with CaptureQueriesContext(connection) as captured:
                work = begin_send(first.pk)
            self.assertIsNotNone(work)
            send_queries.append(len(captured))
            self.assertEqual(deliveries.filter(state="grouped").count(), size - 1)
            self.assertEqual(DeliveryAttempt.objects.filter(delivery__in=deliveries).count(), 1)
            acknowledge_messages(owner, conversation.pk, [message.pk for message in messages])
            with CaptureQueriesContext(connection) as captured:
                self.assertFalse(eligible(work[0]))
            display_queries.append(len(captured))
        self.assertEqual(send_queries[0], send_queries[1])
        self.assertEqual(display_queries[0], display_queries[1])
        self.assertEqual(Notification.objects.filter(recipient=owner).count(), 21)


@override_settings(DEMO_MODE=True)
class DeliveryConcurrencyReviewTests(TransactionTestCase):
    def setUp(self):
        from apps.notifications.models import Delivery, Event, Notification

        cache.clear()
        self.owner = account("review11-race-owner")
        self.reviewer = account("review11-race-staff", "notifications.review")
        event = Event.objects.create(kind="topup.approved", resource_ref=uuid4())
        notice = Notification.objects.create(event=event, recipient=self.owner)
        self.delivery = Delivery.objects.create(
            notification=notice, channel="email", due_at=timezone.now()
        )

    def assert_waiting_on_lock(self, pids):
        deadline = monotonic() + 10
        while monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT bool_and(cardinality(pg_blocking_pids(pid)) > 0) "
                    "FROM unnest(%s::int[]) AS pid",
                    [pids],
                )
                if cursor.fetchone()[0]:
                    return
            sleep(0.01)
        self.fail("The independent PostgreSQL connections did not wait on the held lock.")

    def post_after_competing_identity_change(
        self, path, body, updates, *, authenticated=True, method="POST"
    ):
        ready = ThreadEvent()
        pids = []

        def worker():
            try:
                actor = User.objects.get(pk=self.owner.pk)
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                client = APIClient()
                if authenticated:
                    client.force_authenticate(actor)
                ready.set()
                if method == "PATCH":
                    return client.patch(path, body, format="json").status_code
                return client.post(path, body, format="json").status_code
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                User.objects.select_for_update().get(pk=self.owner.pk)
                future = pool.submit(worker)
                self.assertTrue(ready.wait(10))
                self.assert_waiting_on_lock(pids)
                User.objects.filter(pk=self.owner.pk).update(**updates)
            return future.result(timeout=10)

    def test_email_change_rechecks_current_password_after_waiting_for_identity(self):
        from django.contrib.auth.hashers import make_password

        self.owner.set_password("SyntheticOldReviewPassword!125")
        self.owner.save(update_fields=["password"])
        status = self.post_after_competing_identity_change(
            "/api/v1/auth/users/change-email/",
            {
                "email": "review11-race-new@example.test",
                "current_password": "SyntheticOldReviewPassword!125",
            },
            {"password": make_password("SyntheticNewReviewPassword!125")},
        )
        self.assertEqual(status, 400)
        self.owner.refresh_from_db()
        self.assertIsNone(self.owner.pending_email)

    def test_email_confirmation_rechecks_token_after_pending_address_changes(self):
        from apps.accounts.emails import build_user_token

        self.owner.pending_email = "review11-race-first@example.test"
        self.owner.pending_email_set_at = timezone.now()
        self.owner.save(update_fields=["pending_email", "pending_email_set_at"])
        uid, token = build_user_token(self.owner, "confirm_email")
        original_address = self.owner.email
        status = self.post_after_competing_identity_change(
            "/api/v1/auth/users/confirm-email-change/",
            {"uid": uid, "token": token},
            {
                "pending_email": "review11-race-second@example.test",
                "pending_email_set_at": timezone.now(),
            },
            authenticated=False,
        )
        self.assertEqual(status, 400)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, original_address)
        self.assertEqual(self.owner.pending_email, "review11-race-second@example.test")

    def test_first_password_guard_is_rechecked_after_another_password_wins(self):
        from django.contrib.auth.hashers import make_password

        self.assertFalse(self.owner.has_usable_password())
        status = self.post_after_competing_identity_change(
            "/api/v1/auth/users/set-new-password/",
            {"new_password": "SyntheticLosingReviewPassword!125"},
            {"password": make_password("SyntheticWinningReviewPassword!125")},
        )
        self.assertEqual(status, 400)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.check_password("SyntheticWinningReviewPassword!125"))

    def test_activation_rechecks_a_ban_that_wins_while_identity_is_locked(self):
        from apps.accounts.emails import build_user_token

        self.owner.is_active = False
        self.owner.save(update_fields=["is_active"])
        uid, token = build_user_token(self.owner, "activate")
        status = self.post_after_competing_identity_change(
            "/api/v1/auth/users/activation/",
            {"uid": uid, "token": token},
            {"is_banned": True, "is_active": False},
            authenticated=False,
        )
        self.assertEqual(status, 400)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_banned)
        self.assertFalse(self.owner.is_active)

    def test_identity_patch_does_not_overwrite_a_ban_committed_during_the_request(self):
        status = self.post_after_competing_identity_change(
            "/api/v1/auth/users/me/",
            {"first_name": "Synthetic losing update"},
            {"is_banned": True, "is_active": False},
            method="PATCH",
        )
        self.assertEqual(status, 403)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_banned)
        self.assertFalse(self.owner.is_active)
        self.assertNotEqual(self.owner.first_name, "Synthetic losing update")

    @override_settings(DEMO_MODE=True)
    def test_security_intent_waits_for_closure_and_cannot_restore_the_old_address(self):
        from apps.accounts.closure import close_account
        from apps.notifications.models import SecurityMessage
        from apps.notifications.security import record_security

        self.owner.set_password("SyntheticClosureReviewPassword!125")
        self.owner.save(update_fields=["password"])
        ready = ThreadEvent()
        pids = []

        def worker():
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                ready.set()
                return record_security(self.owner.pk, "reset_password", enqueue=False)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                User.objects.select_for_update(no_key=True).get(pk=self.owner.pk)
                future = pool.submit(worker)
                self.assertTrue(ready.wait(10))
                self.assert_waiting_on_lock(pids)
                close_account(self.owner, "SyntheticClosureReviewPassword!125")
            self.assertIsNone(future.result(timeout=10))
        self.owner.refresh_from_db()
        self.assertIsNotNone(self.owner.closed_at)
        # Only the closing notice exists, and it forgot the address once it was sent.
        self.assertEqual(
            list(SecurityMessage.objects.filter(owner=self.owner).values_list("kind", "recipient")),
            [("account_closed", "")],
        )

    def test_two_workers_waiting_for_one_delivery_create_one_attempt(self):
        from apps.notifications.dispatch import begin_send
        from apps.notifications.models import Delivery, DeliveryAttempt

        ready = [ThreadEvent(), ThreadEvent()]
        pids = [None, None]

        def worker(index):
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids[index] = cursor.fetchone()[0]
                ready[index].set()
                return begin_send(self.delivery.pk) is not None
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            with transaction.atomic():
                Delivery.objects.select_for_update().get(pk=self.delivery.pk)
                futures = [pool.submit(worker, index) for index in range(2)]
                for event in ready:
                    self.assertTrue(event.wait(10))
                self.assert_waiting_on_lock(pids)
            self.assertEqual(sum(future.result(timeout=10) for future in futures), 1)
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.attempts, 1)
        self.assertEqual(DeliveryAttempt.objects.filter(delivery=self.delivery).count(), 1)

    def test_revocation_committed_while_matching_waits_prevents_manual_resolution(self):
        from apps.notifications.models import DeliveryAttempt, DeliveryReconciliation
        from apps.notifications.review import match_delivery

        now = timezone.now()
        self.delivery.state = "unknown"
        self.delivery.outcome = "unknown"
        self.delivery.attempts = 1
        self.delivery.save(update_fields=["state", "outcome", "attempts"])
        attempt = DeliveryAttempt.objects.create(
            delivery=self.delivery,
            number=1,
            outcome="unknown",
            started_at=now,
            lease_until=now + timedelta(seconds=60),
        )
        ready = ThreadEvent()
        pids = []

        def worker():
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                ready.set()
                try:
                    match_delivery(
                        self.reviewer,
                        self.delivery.pk,
                        attempt_id=attempt.pk,
                        outcome="accepted",
                        reason="Synthetic independent provider evidence",
                        evidence="review11:acceptance",
                    )
                except PermissionDenied:
                    return "denied"
                return "resolved"
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                access = StaffAccess.objects.select_for_update().get(user=self.reviewer)
                access.grants = []
                access.save(update_fields=["grants"])
                future = pool.submit(worker)
                self.assertTrue(ready.wait(10))
                self.assert_waiting_on_lock(pids)
            self.assertEqual(future.result(timeout=10), "denied")
        self.delivery.refresh_from_db()
        self.assertEqual(self.delivery.state, "unknown")
        self.assertFalse(DeliveryReconciliation.objects.exists())

    def test_cancellation_winning_booking_lock_suppresses_waiting_pickup_reminder(self):
        from apps.accounts.models import Profile
        from apps.notifications.dispatch import begin_send
        from apps.notifications.models import Delivery, DeliveryAttempt, Reminder
        from apps.notifications.reminders import emit_reminder
        from apps.rentals.booking import confirm_booking
        from apps.rentals.booking_fixtures import fund_wallet, next_rental_day, set_booking_gate
        from apps.rentals.changes import commit_change, preview_change
        from apps.rentals.models import Booking, Unit
        from apps.rentals.quotes import create_phone_quote
        from apps.rentals.test_capacity import make_model

        Profile.objects.filter(user=self.owner).update(phone="+970599000000")
        operations = account("review11-race-ops", "operations")
        finance = account("review11-race-finance", "finance")
        manager = account("review11-race-manager", "settings.manage")
        set_booking_gate(manager, True)
        model = make_model("review11-race-camera")
        Unit.objects.create(model=model, asset_no="review11-race-unit")
        fund_wallet(self.owner, finance, 10000)
        day = next_rental_day(5)
        quote = create_phone_quote(
            operations,
            self.owner.pk,
            day,
            day,
            [{"model": model.slug, "quantity": 1}],
            {"kind": "personal"},
        )
        revision, _ = confirm_booking(self.owner, quote.public_id, quote.revision, uuid4().hex)
        reminder = Reminder.objects.get(booking_id=revision.booking_id, kind="pickup")
        ready = ThreadEvent()
        pids = []

        def worker(delivery_id):
            try:
                with connections["default"].cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                ready.set()
                return begin_send(delivery_id)
            finally:
                connections.close_all()

        with patch("apps.notifications.reminders.timezone.now", return_value=reminder.due_at):
            # Hold the send that follows the commit: the worker below must meet the lock.
            with patch("apps.notifications.dispatch.wake_delivery"):
                emit_reminder(reminder.pk)
            reminder.refresh_from_db()
            delivery = Delivery.objects.get(notification__event_id=reminder.event_id)
            with ThreadPoolExecutor(max_workers=1) as pool:
                with transaction.atomic():
                    Booking.objects.select_for_update().get(pk=revision.booking_id)
                    future = pool.submit(worker, delivery.pk)
                    self.assertTrue(ready.wait(10))
                    self.assert_waiting_on_lock(pids)
                    preview = preview_change(
                        self.owner, revision.booking_id, revision.sequence, "cancel", {}
                    )
                    commit_change(self.owner, revision.booking_id, preview.pk, uuid4().hex)
                self.assertIsNone(future.result(timeout=10))
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "suppressed")
        self.assertFalse(DeliveryAttempt.objects.filter(delivery=delivery).exists())
