from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic, sleep
from uuid import uuid4

from django.core.cache import cache
from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.closure import close_account
from apps.accounts.models import AuditEvent, StaffAccess, User
from apps.files.models import FileObject
from apps.files.services import cleanup_file, create_upload
from apps.rentals.booking import BookingConflict
from apps.rentals.booking_fixtures import fund_wallet
from apps.wallet.ledger import create_hold
from apps.wallet.models import Hold, TopUpRequest, Wallet
from apps.wallet.services import correct_topup
from apps.wallet.test_fixtures import account, receipt

from .models import Assignment, Conversation, MessageReceipt, SupportPreference
from .services import (
    acknowledge_messages,
    assign_conversation,
    change_state,
    create_conversation,
    send_message,
    update_preference,
)


@override_settings(ISOLATED_SUPPORT=True, ISOLATED_ACCOUNT_CLOSURE=True)
class SupportIndependentReviewTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.storage = TemporaryDirectory()
        self.addCleanup(self.storage.cleanup)
        settings = override_settings(PRIVATE_MEDIA_ROOT=self.storage.name)
        settings.enable()
        self.addCleanup(settings.disable)
        self.owner = account("review-support-owner")
        self.agent = account("review-support-agent", "support")
        self.manager = account("review-support-manager", "support.assign")
        self.finance = account("review-support-finance", "finance")

    def expired_attachment(self, *, topup=None):
        conversation = create_conversation(self.owner, topup_id=topup.public_id if topup else None)
        image = create_upload(self.owner, receipt(), "support_image")
        send_message(self.owner, conversation.pk, "evidence", "Evidence", files=[image.public_id])
        change_state(self.owner, conversation.pk, "closed")
        old = timezone.now() - timedelta(days=40)
        Conversation.objects.filter(pk=conversation.pk).update(closed_at=old, reviewed_at=old)
        FileObject.objects.filter(pk=image.pk).update(expires_at=old, retained_until=old)
        if topup:
            TopUpRequest.objects.filter(pk=topup.pk).update(closed_at=old)
        return conversation, image

    def wait_for_locked_action(self, lock, action, before_commit):
        barrier = Barrier(2, timeout=10)
        pids = []

        def contender():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                return action()
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                lock()
                future = pool.submit(contender)
                barrier.wait()
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pids[0]])
                        if cursor.fetchone()[0]:
                            break
                    if future.done():
                        self.fail("The contender completed before waiting on the domain lock.")
                    sleep(0.01)
                else:
                    self.fail("The contender did not wait on the expected PostgreSQL lock.")
                before_commit()
            return future.result(timeout=10)

    def test_topup_context_uses_public_uuid_and_hides_financial_details(self):
        wallet = fund_wallet(self.owner, self.finance, 100)
        topup = wallet.topups.get()
        client = APIClient()
        client.force_authenticate(self.owner)
        response = client.post(
            "/api/v1/conversations/", {"topup_id": str(topup.public_id)}, format="json"
        )
        self.assertEqual(response.status_code, 201, response.data)
        conversation = Conversation.objects.get(pk=response.data["id"])
        self.assertEqual(conversation.topup_id, topup.pk)
        assign_conversation(self.manager, conversation.pk, self.agent.pk)
        client.force_authenticate(self.agent)
        detail = client.get(f"/api/v1/conversations/{conversation.pk}/")
        self.assertEqual(detail.status_code, 200, detail.data)
        self.assertEqual(detail.data["topup_id"], str(topup.public_id))
        for field in ("requested_minor", "evidence", "submitted_reference", "wallet"):
            self.assertNotIn(field, detail.data)
        self.assertEqual(client.get(f"/api/v1/topups/{topup.public_id}/proof/").status_code, 404)

    def test_system_cleanup_still_purges_expired_files_for_banned_owner(self):
        _, image = self.expired_attachment()
        User.objects.filter(pk=self.owner.pk).update(is_banned=True, is_active=False)
        self.assertTrue(cleanup_file(image.pk))
        image.refresh_from_db()
        self.assertEqual(image.state, FileObject.State.PURGED)

    def test_correction_remainder_preserves_linked_support_evidence(self):
        wallet = fund_wallet(self.owner, self.finance, 100)
        create_hold(wallet.pk, self.owner, Hold.Kind.DEPOSIT, uuid4(), 100)
        topup = wallet.topups.get()
        _, image = self.expired_attachment(topup=topup)
        correct_topup(self.finance, topup.public_id, "Correction still needs review")
        self.assertEqual(topup.correction.remainder_minor, 100)
        TopUpRequest.objects.filter(pk=topup.pk).update(
            closed_at=timezone.now() - timedelta(days=40)
        )
        self.assertFalse(cleanup_file(image.pk))
        image.refresh_from_db()
        self.assertEqual(image.state, FileObject.State.READY)

    def test_cleanup_waits_for_committed_reopen(self):
        conversation, image = self.expired_attachment()
        result = self.wait_for_locked_action(
            lambda: Conversation.objects.select_for_update().get(pk=conversation.pk),
            lambda: cleanup_file(image.pk),
            lambda: change_state(self.owner, conversation.pk, "open"),
        )
        self.assertFalse(result)
        image.refresh_from_db()
        self.assertEqual(image.state, FileObject.State.READY)

    def test_cleanup_rechecks_correction_after_waiting_for_wallet(self):
        wallet = fund_wallet(self.owner, self.finance, 100)
        create_hold(wallet.pk, self.owner, Hold.Kind.DEPOSIT, uuid4(), 100)
        topup = wallet.topups.get()
        _, image = self.expired_attachment(topup=topup)

        def correct():
            correct_topup(self.finance, topup.public_id, "Concurrent correction review")
            TopUpRequest.objects.filter(pk=topup.pk).update(
                closed_at=timezone.now() - timedelta(days=40)
            )

        result = self.wait_for_locked_action(
            lambda: Wallet.objects.select_for_update().get(pk=wallet.pk),
            lambda: cleanup_file(image.pk),
            correct,
        )
        self.assertFalse(result)
        image.refresh_from_db()
        self.assertEqual(image.state, FileObject.State.READY)

    def test_revoked_agent_with_assignment_cannot_close_and_destroy_responsibility(self):
        conversation = create_conversation(self.owner)
        assign_conversation(self.manager, conversation.pk, self.agent.pk)
        self.agent.set_password("ReviewSupportPass123")
        self.agent.save(update_fields=["password"])
        StaffAccess.objects.filter(user=self.agent).update(grants=[])
        with self.assertRaises(BookingConflict) as raised:
            close_account(self.agent, "ReviewSupportPass123")
        self.assertIn("support_assignments", raised.exception.detail["blockers"])
        self.agent.refresh_from_db()
        self.assertIsNone(self.agent.closed_at)
        self.assertTrue(Assignment.objects.filter(agent=self.agent, ended_at__isnull=True).exists())

    def test_closed_customer_still_allows_assignment_responsibility_to_be_resolved(self):
        conversation = create_conversation(self.owner)
        assign_conversation(self.manager, conversation.pk, self.agent.pk)
        self.owner.set_password("ReviewCustomerPass123")
        self.owner.save(update_fields=["password"])
        close_account(self.owner, "ReviewCustomerPass123")
        assign_conversation(self.manager, conversation.pk, None)
        conversation.refresh_from_db()
        self.assertIsNone(conversation.assigned_to_id)
        self.assertFalse(
            Assignment.objects.filter(agent=self.agent, ended_at__isnull=True).exists()
        )

    def test_closure_resets_live_support_preference_and_keeps_its_audit(self):
        update_preference(self.owner, True)
        self.owner.set_password("ReviewPreferencePass123")
        self.owner.save(update_fields=["password"])
        close_account(self.owner, "ReviewPreferencePass123")
        self.assertFalse(SupportPreference.objects.get(owner=self.owner).email_enabled)
        self.assertTrue(
            AuditEvent.objects.filter(actor=self.owner, action="support.preference").exists()
        )

    def test_closed_foreign_conversation_is_hidden_on_every_write_route(self):
        conversation = create_conversation(self.owner)
        assign_conversation(self.manager, conversation.pk, self.agent.pk)
        message, _ = send_message(self.owner, conversation.pk, "closed-question", "Question")
        assign_conversation(self.manager, conversation.pk, None)
        self.owner.set_password("ReviewForeignClosedPass123")
        self.owner.save(update_fields=["password"])
        close_account(self.owner, "ReviewForeignClosedPass123")
        client = APIClient()
        for actor in (self.finance, self.agent):
            client.force_authenticate(actor)
            for path, body in (
                (f"conversations/{conversation.pk}/messages/", {"body": "Forbidden"}),
                (f"conversations/{conversation.pk}/receipts/", {"messages": [str(message.pk)]}),
                (f"conversations/{conversation.pk}/state/", {"state": "open"}),
                (f"staff/conversations/{conversation.pk}/notes/", {"body": "Forbidden"}),
            ):
                response = client.post(
                    f"/api/v1/{path}",
                    body,
                    format="json",
                    HTTP_IDEMPOTENCY_KEY="foreign-closed",
                )
                self.assertEqual(response.status_code, 404, (actor.pk, path, response.data))

    def test_linked_file_metadata_rechecks_scope_but_unlinked_upload_stays_owned(self):
        conversation = create_conversation(self.owner)
        assign_conversation(self.manager, conversation.pk, self.agent.pk)
        linked = create_upload(self.agent, receipt("Team evidence"), "support_image")
        send_message(
            self.agent,
            conversation.pk,
            "team-image",
            "Team evidence",
            files=[linked.public_id],
            internal=True,
        )
        unlinked = create_upload(self.agent, receipt("Unlinked upload"), "support_image")
        client = APIClient()
        client.force_authenticate(self.agent)
        path = f"/api/v1/files/{linked.public_id}/"
        self.assertEqual(client.get(path).status_code, 200)
        assign_conversation(self.manager, conversation.pk, None)
        StaffAccess.objects.filter(user=self.agent).update(grants=[])
        self.assertEqual(client.get(f"/api/v1/files/{unlinked.public_id}/").status_code, 200)
        response = client.get(path)
        self.assertEqual(response.status_code, 404, response.data)

    def test_reassignment_winning_lock_prevents_stale_display_receipt(self):
        conversation = create_conversation(self.owner)
        assign_conversation(self.manager, conversation.pk, self.agent.pk)
        message, _ = send_message(self.owner, conversation.pk, "question", "Question")

        def acknowledge():
            from rest_framework.exceptions import NotFound

            try:
                acknowledge_messages(self.agent, conversation.pk, [message.pk])
                return "acknowledged"
            except NotFound:
                return "denied"

        result = self.wait_for_locked_action(
            lambda: Conversation.objects.select_for_update().get(pk=conversation.pk),
            acknowledge,
            lambda: assign_conversation(self.manager, conversation.pk, None),
        )
        self.assertEqual(result, "denied")
        self.assertFalse(MessageReceipt.objects.filter(message=message).exists())
