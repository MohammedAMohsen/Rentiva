import tempfile
from datetime import UTC, datetime, timedelta
from datetime import timezone as dt_timezone
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import NotFound
from rest_framework.test import APIClient

from apps.accounts.closure import close_account
from apps.accounts.models import StaffAccess
from apps.files.models import FileObject
from apps.files.services import cleanup_file, create_upload
from apps.notifications.models import Delivery, Event, Notification
from apps.rentals.booking import BookingConflict
from apps.wallet.test_fixtures import account, receipt

from .hours import support_hours
from .models import Assignment, Attachment, Conversation, Message, MessageReceipt
from .services import (
    acknowledge_messages,
    assign_conversation,
    change_state,
    create_conversation,
    eligible_support_email,
    pending_support_email_groups,
    send_message,
    update_preference,
)


@override_settings(DEMO_MODE=True)
class SupportTests(TransactionTestCase):
    def setUp(self):
        cache.clear()
        self.storage = tempfile.TemporaryDirectory()
        self.addCleanup(self.storage.cleanup)
        self.settings = override_settings(PRIVATE_MEDIA_ROOT=self.storage.name)
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        self.owner = account("support-owner")
        self.other = account("support-other")
        self.agent = account("support-agent", "support")
        self.second = account("support-second", "support")
        self.manager = account("support-manager", "support.assign")
        self.ops = account("support-ops", "operations")
        self.conversation = create_conversation(self.owner)
        assign_conversation(self.manager, self.conversation.pk, self.agent.pk)
        self.client = APIClient()

    def request(self, actor, method, path, body=None, **headers):
        self.client.force_authenticate(actor)
        return getattr(self.client, method)(path, body or {}, format="json", **headers)

    def path(self, suffix=""):
        return f"/api/v1/conversations/{self.conversation.pk}/{suffix}"

    def image(self, actor=None):
        return create_upload(actor or self.owner, receipt(), "support_image")

    def test_isolation_all_conversation_routes(self):
        message, _ = send_message(self.owner, self.conversation.pk, "first", "Private")
        for actor in (self.other, self.ops, self.manager, self.second):
            for method, suffix, data in (
                ("get", "", {}),
                ("get", "messages/", {}),
                ("post", "messages/", {"body": "bad"}),
                ("post", "receipts/", {"messages": [str(message.pk)]}),
                ("post", "state/", {"state": "closed"}),
            ):
                response = self.request(
                    actor, method, self.path(suffix), data, HTTP_IDEMPOTENCY_KEY="attempt"
                )
                self.assertEqual(response.status_code, 404, (actor.pk, suffix, response.data))

    def test_anonymous_and_list_scope(self):
        self.assertEqual(self.request(None, "get", self.path()).status_code, 401)
        for actor, count in ((self.owner, 1), (self.other, 0), (self.agent, 1), (self.second, 0)):
            self.assertEqual(
                self.request(actor, "get", "/api/v1/conversations/").data["count"], count
            )

    def test_assignment_queue_does_not_grant_content(self):
        send_message(self.owner, self.conversation.pk, "first", "Secret")
        response = self.request(self.manager, "get", "/api/v1/staff/conversations/")
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("Secret", str(response.data))
        self.assertEqual(
            self.request(self.agent, "get", "/api/v1/staff/conversations/").status_code, 403
        )
        self.assertEqual(Assignment.objects.filter(ended_at__isnull=True).count(), 1)

    def test_idempotent_send_and_conflict(self):
        first, created = send_message(self.agent, self.conversation.pk, "same", "Visible")
        second, repeated = send_message(self.agent, self.conversation.pk, "same", "Visible")
        self.assertTrue(created)
        self.assertFalse(repeated)
        self.assertEqual(first.pk, second.pk)
        self.assertEqual(Event.objects.filter(kind="support.reply").count(), 1)
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(Delivery.objects.count(), 1)
        with self.assertRaises(BookingConflict):
            send_message(self.agent, self.conversation.pk, "same", "Changed")

    def test_internal_notes_separate_no_notification_or_ids(self):
        note, _ = send_message(self.agent, self.conversation.pk, "note", "TEAM", internal=True)
        send_message(self.agent, self.conversation.pk, "reply", "VISIBLE")
        response = self.request(self.owner, "get", self.path("messages/"))
        self.assertNotIn(str(note.pk), str(response.data))
        self.assertNotIn("TEAM", str(response.data))
        self.assertNotIn("seq", str(response.data))
        self.assertNotIn("sender", str(response.data))
        self.assertEqual(Notification.objects.count(), 1)
        self.assertEqual(
            self.request(
                self.owner, "get", f"/api/v1/staff/conversations/{self.conversation.pk}/notes/"
            ).status_code,
            404,
        )

    def test_team_only_actions_do_not_change_what_the_customer_sees(self):
        from .services import set_preservation_hold

        def customer_view():
            return [
                self.request(self.owner, "get", path).data
                for path in (self.path(), self.path("messages/"), "/api/v1/conversations/")
            ]

        create_conversation(self.owner)
        send_message(self.owner, self.conversation.pk, "question", "Question")
        before = customer_view()
        send_message(self.agent, self.conversation.pk, "note", "Private", internal=True)
        set_preservation_hold(self.manager, self.conversation.pk, True, "Private reason")
        assign_conversation(self.manager, self.conversation.pk, self.second.pk)
        after = customer_view()
        self.assertEqual(before[0], after[0])
        self.assertEqual(before[1]["results"], after[1]["results"])
        # A page the customer left open keeps loading after a reassignment.
        resumed = self.request(
            self.owner, "get", self.path(f"messages/?after={before[1]['after']}")
        )
        self.assertEqual(resumed.status_code, 200, resumed.data)
        self.assertEqual(before[2], after[2])
        send_message(self.second, self.conversation.pk, "reply", "Reply")
        self.assertGreater(customer_view()[0]["updated_at"], before[0]["updated_at"])

    def test_fetch_does_not_acknowledge_and_first_display_is_stable(self):
        message, _ = send_message(self.owner, self.conversation.pk, "customer", "Question")
        self.request(self.agent, "get", "/api/v1/conversations/")
        self.request(self.agent, "get", self.path("messages/"))
        self.assertFalse(MessageReceipt.objects.exists())
        acknowledge_messages(self.agent, self.conversation.pk, [message.pk])
        first = MessageReceipt.objects.get().shown_at
        acknowledge_messages(self.agent, self.conversation.pk, [message.pk, message.pk])
        self.assertEqual(MessageReceipt.objects.get().shown_at, first)
        row = self.request(self.owner, "get", self.path("messages/")).data["results"][0]
        self.assertIsNotNone(row["shown_at"])
        self.assertNotIn("viewer", row)

    def test_receipt_rejects_wrong_sender_internal_or_other_conversation(self):
        own, _ = send_message(self.agent, self.conversation.pk, "reply", "Reply")
        internal, _ = send_message(self.agent, self.conversation.pk, "note", "Note", internal=True)
        other = create_conversation(self.other)
        alien, _ = send_message(self.other, other.pk, "alien", "Alien")
        for message in (own, internal, alien):
            self.assertEqual(
                self.request(
                    self.agent, "post", self.path("receipts/"), {"messages": [str(message.pk)]}
                ).status_code,
                404,
            )

    def test_reassignment_invalidates_access_receipts_and_cursor(self):
        message, _ = send_message(self.owner, self.conversation.pk, "first", "Question")
        cursor = self.request(self.agent, "get", self.path("messages/")).data["after"]
        assign_conversation(self.manager, self.conversation.pk, self.second.pk)
        self.assertEqual(
            self.request(
                self.agent, "post", self.path("receipts/"), {"messages": [str(message.pk)]}
            ).status_code,
            404,
        )
        self.assertEqual(
            self.request(
                self.second, "get", self.path("messages/") + f"?after={cursor}"
            ).status_code,
            404,
        )
        assign_conversation(self.manager, self.conversation.pk, self.agent.pk)
        self.assertEqual(
            self.request(
                self.agent, "get", self.path("messages/") + f"?after={cursor}"
            ).status_code,
            404,
        )

    def test_revoked_grant_is_checked_in_same_session(self):
        send_message(self.owner, self.conversation.pk, "first", "Question")
        StaffAccess.objects.filter(user=self.agent).update(grants=[])
        self.assertEqual(self.request(self.agent, "get", self.path("messages/")).status_code, 404)

    def test_reconnect_all_batches_and_backwards(self):
        start = self.request(self.owner, "get", self.path("messages/")).data["after"]
        visible = []
        for number in range(24):
            message, _ = send_message(
                self.agent, self.conversation.pk, f"reply{number}", str(number)
            )
            visible.append(str(message.pk))
            send_message(self.agent, self.conversation.pk, f"note{number}", "TEAM", internal=True)
        found = []
        cursor = start
        for _ in range(3):
            page = self.request(self.owner, "get", self.path("messages/") + f"?after={cursor}").data
            found.extend(row["id"] for row in page["results"])
            cursor = page["after"]
        self.assertEqual(found, visible)
        previous = self.request(
            self.owner, "get", self.path("messages/") + f"?before={page['before']}"
        ).data
        self.assertEqual([r["id"] for r in previous["results"]], visible[10:20])
        self.assertFalse(page["has_more"])

    def test_cursor_cannot_be_used_by_another_owner_or_conversation(self):
        cursor = self.request(self.owner, "get", self.path("messages/")).data["after"]
        second = create_conversation(self.owner)
        self.assertEqual(
            self.request(
                self.owner, "get", f"/api/v1/conversations/{second.pk}/messages/?after={cursor}"
            ).status_code,
            404,
        )
        self.assertEqual(
            self.request(self.owner, "get", self.path("messages/") + "?after=wrong").status_code,
            400,
        )

    def test_attachment_atomicity_and_three_limit(self):
        image = self.image()
        self.assertEqual(FileObject.objects.get(pk=image.pk).state, "ready")
        with self.assertRaises(NotFound):
            send_message(
                self.owner,
                self.conversation.pk,
                "partial",
                "No partial",
                files=[image.public_id, uuid4()],
            )
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Attachment.objects.exists())
        message, _ = send_message(
            self.owner, self.conversation.pk, "first", "Image", files=[image.public_id]
        )
        self.assertEqual(message.attachments.count(), 1)
        response = self.request(
            self.owner,
            "post",
            self.path("messages/"),
            {"body": "four", "files": [str(uuid4()) for _ in range(4)]},
            HTTP_IDEMPOTENCY_KEY="four",
        )
        self.assertEqual(response.status_code, 400)

    def test_attachment_download_rechecks_assignment_and_internal_visibility(self):
        image = self.image(self.agent)
        send_message(
            self.agent, self.conversation.pk, "note", "TEAM", files=[image.public_id], internal=True
        )
        url = f"/api/v1/support/attachments/{image.public_id}/"
        self.assertEqual(self.request(self.owner, "get", url).status_code, 404)
        descriptor = self.request(self.agent, "get", url).data
        response = self.request(
            self.agent,
            "get",
            descriptor["url"],
            HTTP_X_FILE_REFERENCE=descriptor["download_reference"],
        )
        self.assertEqual(response.status_code, 200)
        response.close()
        assign_conversation(self.manager, self.conversation.pk, self.second.pk)
        self.assertEqual(
            self.request(
                self.agent,
                "get",
                descriptor["url"],
                HTTP_X_FILE_REFERENCE=descriptor["download_reference"],
            ).status_code,
            404,
        )

    def test_notice_read_does_not_mean_message_display(self):
        send_message(self.agent, self.conversation.pk, "reply", "Reply")
        notice = Notification.objects.get()
        self.assertEqual(
            self.request(
                self.owner, "post", f"/api/v1/notifications/{notice.pk}/read/"
            ).status_code,
            200,
        )
        self.assertFalse(MessageReceipt.objects.exists())
        self.assertEqual(
            self.request(
                self.other, "post", f"/api/v1/notifications/{notice.pk}/read/"
            ).status_code,
            404,
        )

    def test_optional_email_due_preference_display_and_grouping(self):
        message, _ = send_message(self.agent, self.conversation.pk, "reply", "Reply")
        delivery = Delivery.objects.select_related("notification__event").get()
        self.assertEqual(delivery.due_at, message.created_at + timedelta(minutes=15))
        # The mail is on until the customer stops it.
        self.assertTrue(eligible_support_email(delivery, now=delivery.due_at))
        update_preference(self.owner, False)
        self.assertFalse(eligible_support_email(delivery, now=delivery.due_at))
        update_preference(self.owner, True)
        self.assertFalse(
            eligible_support_email(delivery, now=delivery.due_at - timedelta(microseconds=1))
        )
        self.assertTrue(eligible_support_email(delivery, now=delivery.due_at))
        # An important reply is sent at once; hold it to see the group before sending.
        with patch("apps.notifications.dispatch.wake_delivery"):
            second, _ = send_message(
                self.agent, self.conversation.pk, "second", "Second", important=True
            )
        immediate = (
            Delivery.objects.select_related("notification__event").exclude(pk=delivery.pk).get()
        )
        self.assertEqual(immediate.due_at, second.created_at)
        self.assertEqual(
            len(
                pending_support_email_groups(self.owner, now=delivery.due_at)[
                    str(self.conversation.pk)
                ]
            ),
            2,
        )
        acknowledge_messages(self.owner, self.conversation.pk, [message.pk])
        self.assertFalse(eligible_support_email(delivery, now=delivery.due_at))
        update_preference(self.owner, False)
        self.assertFalse(eligible_support_email(immediate))

    def test_email_intent_survives_rollback_and_closed_account_suppresses(self):
        with patch("apps.support.services.audit", side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                send_message(self.agent, self.conversation.pk, "rollback", "rollback")
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Delivery.objects.exists())
        send_message(self.agent, self.conversation.pk, "valid", "Reply", important=True)
        update_preference(self.owner, True)
        self.owner.set_password("ClosurePass123")
        self.owner.save()
        close_account(self.owner, "ClosurePass123")
        self.assertFalse(
            eligible_support_email(
                Delivery.objects.select_related("notification__event").get(
                    notification__event__kind="support.reply"
                )
            )
        )
        self.assertEqual(Message.objects.get().body, "")

    def test_orphan_expiry_closed_retention_and_reopening(self):
        image = self.image()
        self.assertFalse(cleanup_file(image.pk))
        FileObject.objects.filter(pk=image.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertTrue(cleanup_file(image.pk))
        image = self.image()
        send_message(self.owner, self.conversation.pk, "image", "Image", files=[image.public_id])
        FileObject.objects.filter(pk=image.pk).update(
            expires_at=timezone.now() - timedelta(days=40)
        )
        self.assertFalse(cleanup_file(image.pk))
        change_state(self.owner, self.conversation.pk, "closed")
        self.assertFalse(cleanup_file(image.pk))
        old = timezone.now() - timedelta(days=31)
        Conversation.objects.filter(pk=self.conversation.pk).update(closed_at=old, reviewed_at=old)
        change_state(self.owner, self.conversation.pk, "open")
        self.assertFalse(cleanup_file(image.pk))
        Conversation.objects.filter(pk=self.conversation.pk).update(
            state="closed", closed_at=old, reviewed_at=old
        )
        self.assertTrue(cleanup_file(image.pk))
        self.assertEqual(FileObject.objects.get(pk=image.pk).state, "purged")

    def test_support_hours_holiday_weekend_and_boundary(self):
        zone = dt_timezone(timedelta(hours=2))
        for date, hour, opened, next_day in (
            (15, 9, True, None),
            (15, 18, False, 16),
            (18, 10, False, 19),
            (13, 10, False, 15),
        ):
            result = support_hours(datetime(2026, 11, date, hour, tzinfo=zone))
            self.assertEqual(result["open"], opened)
            if next_day:
                self.assertIn(f"2026-11-{next_day:02d}T09:00", result["next_opening"])

    def test_outside_hours_messages_are_accepted(self):
        with patch(
            "apps.support.hours.timezone.now",
            return_value=datetime(2026, 11, 13, 20, tzinfo=UTC),
        ):
            self.assertFalse(support_hours()["open"])
            self.assertTrue(send_message(self.owner, self.conversation.pk, "late", "Late")[1])

    def test_topup_context_uses_public_id_and_summary_only(self):
        from apps.wallet.models import TopUpRequest, Wallet

        wallet = Wallet.objects.create(owner=self.owner, currency="USD", exponent=2)
        evidence = FileObject.objects.create(
            owner=self.owner,
            purpose="transfer_proof",
            source_key="quarantine/context",
            storage_key="proof/context",
            expires_at=timezone.now() + timedelta(hours=24),
        )
        topup = TopUpRequest.objects.create(
            wallet=wallet,
            evidence=evidence,
            requested_minor=100,
            submitted_reference="PRIVATE-REFERENCE",
        )
        body = {"topup_id": str(topup.public_id)}
        response = self.request(self.owner, "post", "/api/v1/conversations/", body)
        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["topup_id"], str(topup.public_id))
        assign_conversation(self.manager, response.data["id"], self.agent.pk)
        summary = self.request(
            self.agent, "get", f"/api/v1/conversations/{response.data['id']}/"
        ).data
        self.assertEqual(summary["topup_state"], "submitted")
        self.assertNotIn("requested_minor", summary)
        self.assertNotIn("PRIVATE", str(summary))
        self.assertNotIn(str(evidence.public_id), str(summary))
        self.assertEqual(
            self.request(self.other, "post", "/api/v1/conversations/", body).status_code, 404
        )

    def test_invalid_and_oversized_images_and_pixel_limit(self):
        from django.core.files.uploadedfile import SimpleUploadedFile

        from apps.files.services import UploadTooLarge

        with self.assertRaises(UploadTooLarge):
            create_upload(
                self.owner,
                SimpleUploadedFile("big.png", b"x" * (5 * 1024 * 1024 + 1)),
                "support_image",
            )
        for upload in (
            SimpleUploadedFile("invalid.png", b"not an image"),
            receipt(size=(5000, 4001)),
        ):
            image = create_upload(self.owner, upload, "support_image")
            image.refresh_from_db()
            self.assertEqual(image.state, "rejected")

    def test_processed_copy_strips_exif_and_expires_after_24_hours(self):
        from PIL import Image

        from apps.files.storage import private_storage

        exif = Image.Exif()
        exif[270] = "Sensitive location"
        image = create_upload(self.owner, receipt(format="JPEG", exif=exif), "support_image")
        image.refresh_from_db()
        self.assertAlmostEqual(
            (image.expires_at - image.created_at).total_seconds(), 86400, delta=2
        )
        with private_storage().open(image.storage_key) as handle:
            processed = Image.open(handle)
            self.assertFalse(processed.getexif())
            self.assertNotIn("exif", processed.info)
        self.assertFalse(private_storage().exists(image.source_key))

    def test_expired_not_ready_and_foreign_files_never_link(self):
        from apps.files.services import FileNotReady

        own = self.image()
        FileObject.objects.filter(pk=own.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with self.assertRaises(FileNotReady):
            send_message(
                self.owner, self.conversation.pk, "expired", "Expired", files=[own.public_id]
            )
        foreign = self.image(self.other)
        with self.assertRaises(NotFound):
            send_message(
                self.owner, self.conversation.pk, "foreign", "Foreign", files=[foreign.public_id]
            )
        self.assertFalse(Message.objects.exists())

    def test_message_page_query_count_does_not_grow_with_messages(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        from .reads import read_messages

        for number in range(10):
            send_message(self.owner, self.conversation.pk, str(number), "Message")
        read_messages(self.owner, self.conversation.pk)
        with CaptureQueriesContext(connection) as first:
            read_messages(self.owner, self.conversation.pk)
        for number in range(10, 100):
            send_message(self.owner, self.conversation.pk, str(number), "Message")
        with self.assertNumQueries(len(first)):
            read_messages(self.owner, self.conversation.pk)

    def test_documented_hold_release_resets_retention(self):
        from .services import set_preservation_hold

        image = self.image()
        send_message(self.owner, self.conversation.pk, "held", "Preserve", files=[image.public_id])
        old = timezone.now() - timedelta(days=40)
        FileObject.objects.filter(pk=image.pk).update(expires_at=old)
        Conversation.objects.filter(pk=self.conversation.pk).update(
            state="closed", closed_at=old, reviewed_at=old
        )
        set_preservation_hold(self.manager, self.conversation.pk, True, "Independent review")
        self.assertFalse(cleanup_file(image.pk))
        set_preservation_hold(self.manager, self.conversation.pk, False, "Review resolved")
        self.assertFalse(cleanup_file(image.pk))
        Conversation.objects.filter(pk=self.conversation.pk).update(reviewed_at=old)
        self.assertTrue(cleanup_file(image.pk))

    def test_closure_keeps_protected_general_content_and_hides_other_images(self):
        from .services import set_preservation_hold

        image = self.image()
        send_message(self.owner, self.conversation.pk, "held", "Protected", files=[image.public_id])
        set_preservation_hold(self.manager, self.conversation.pk, True, "Protected case history")
        self.owner.set_password("ClosurePass123")
        self.owner.save()
        close_account(self.owner, "ClosurePass123")
        self.assertEqual(Message.objects.get().body, "Protected")
        response = self.request(self.agent, "get", self.path("messages/"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["results"][0]["body"], "Protected")
        write = self.request(
            self.agent,
            "post",
            self.path("messages/"),
            {"body": "New content"},
            HTTP_IDEMPOTENCY_KEY="closed-write",
        )
        self.assertEqual(write.status_code, 403)
