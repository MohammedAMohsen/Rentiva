from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import AuditEvent, Profile, StaffAccess
from apps.support.models import SupportPreference
from apps.wallet.test_fixtures import account

from .channels import ChannelResult
from .dispatch import dispatch_delivery
from .documents import TITLES
from .kinds import BELL_ONLY, MAIL_ONLY, MAIL_SWITCHES
from .links import page_path
from .models import Delivery, Event, Notification
from .security import record_security
from .services import record_result
from .staff import notify_staff
from .staff_documents import TITLES as STAFF_TITLES

MONEY = {"currency": "USD", "exponent": 2, "amount_minor": 12500}
URL = "/api/v1/notifications/"


@override_settings(DEMO_MODE=True)
class BellTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("bell-owner")
        self.finance = account("bell-finance", "finance")
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def approved(self):
        facts = {**MONEY, "available_minor": 20000, "zone": "Asia/Gaza", "reference": "R-1"}
        return record_result("topup.approved", uuid4(), self.owner.pk, facts=facts)

    def test_each_notice_has_words_a_page_and_a_receipt_in_the_readers_language(self):
        notice = self.approved()
        for language, title, body in (
            ("ar", "اعتُمدت تعبئتك", "أُضيف 125.00 USD إلى رصيدك."),
            ("en", "Your top-up was approved", "125.00 USD was added to your balance."),
        ):
            with self.subTest(language=language):
                Profile.objects.filter(user=self.owner).update(preferred_language=language)
                self.owner.refresh_from_db()
                self.client.force_authenticate(self.owner)
                (row,) = self.client.get(URL).data["results"]
                self.assertEqual((row["title"], row["body"]), (title, body))
        self.assertEqual(row["link"], f"/account/wallet/topups/{notice.event.resource_ref}")
        self.assertEqual(row["receipt_number"], notice.event.receipt.number)
        self.assertRegex(row["receipt_number"], r"^RC-\d{4}-\d{6}$")
        self.assertEqual(
            (row["category"], row["importance"], row["audience"]), ("money", "normal", "customer")
        )

    def test_read_all_keeps_what_arrived_after_the_list(self):
        first, second = self.approved(), self.approved()
        foreign = record_result("topup.approved", uuid4(), self.finance.pk)
        path = URL + "read-all/"
        self.assertEqual(self.client.post(path, {}, format="json").status_code, 400)
        result = self.client.post(path, {"up_to": first.pk}, format="json")
        self.assertEqual(result.data, {"unread": 1})
        unread = self.client.get(URL + "?unread=true").data["results"]
        self.assertEqual([row["id"] for row in unread], [second.pk])
        self.assertEqual(
            self.client.post(path, {"up_to": foreign.pk}, format="json").data, {"unread": 0}
        )
        foreign.refresh_from_db()
        self.assertIsNone(foreign.read_at)
        self.client.force_authenticate(None)
        self.assertEqual(self.client.post(path, {"up_to": 1}, format="json").status_code, 401)

    def test_a_staff_notice_disappears_with_its_grant(self):
        notify_staff("staff.topup_waiting", uuid4(), "finance", facts=MONEY)
        self.client.force_authenticate(self.finance)
        (row,) = self.client.get(URL).data["results"]
        self.assertEqual((row["audience"], row["category"]), ("staff", "money"))
        self.assertTrue(row["link"].startswith("/staff/finance/topups/"))
        StaffAccess.objects.filter(user=self.finance).update(grants=["support"])
        self.assertEqual(self.client.get(URL).data["count"], 0)
        self.assertEqual(self.client.get(URL + "unread/").data, {"unread": 0})
        self.assertEqual(self.client.post(f"{URL}{row['id']}/read/").status_code, 404)

    def test_sign_in_links_stay_out_of_the_bell(self):
        record_security(self.owner.pk, "reset_password", enqueue=False)
        self.assertEqual(self.client.get(URL + "unread/").data, {"unread": 0})
        record_security(self.owner.pk, "password_changed", enqueue=False)
        (row,) = self.client.get(URL).data["results"]
        self.assertEqual(row["link"], "/account/security")
        self.assertEqual(row["importance"], "high")

    def test_an_event_saved_before_facts_existed_still_reads_well(self):
        for kind in TITLES:
            event = Event.objects.create(kind=kind, resource_ref=uuid4())
            Notification.objects.create(event=event, recipient=self.owner)
        rows = []
        for page in range(1, len(TITLES) // 10 + 2):
            rows += self.client.get(f"{URL}?page={page}").data["results"]
        self.assertEqual({row["kind"] for row in rows}, set(TITLES))
        for row in rows:
            self.assertTrue(row["title"] and row["body"], row["kind"])

    def test_no_kind_opens_the_api_and_every_kind_is_known(self):
        mailed = {kind for kinds in MAIL_SWITCHES.values() for kind in kinds}
        self.assertEqual(
            mailed | BELL_ONLY,
            {kind for kind in {*TITLES, *STAFF_TITLES} if not kind.startswith("security.")},
        )
        for kind in mailed | BELL_ONLY | MAIL_ONLY:
            path = page_path(Event(kind=kind, resource_ref=uuid4()))
            self.assertRegex(path, r"^/(account|staff)(/|$)")

    def test_choices_change_alone_and_cover_only_what_may_stop(self):
        path = URL + "preferences/"
        everything = {
            "support_email": True,
            "pickup_reminder_email": True,
            "staff_digest_email": True,
        }
        self.assertEqual(self.client.get(path).data, everything)
        self.assertFalse(SupportPreference.objects.exists())
        changed = self.client.patch(path, {"pickup_reminder_email": False}, format="json")
        self.assertEqual(changed.data, {**everything, "pickup_reminder_email": False})
        for refused in ({}, {"return_reminder_email": False}, {"money_email": False}):
            self.assertEqual(self.client.patch(path, refused, format="json").status_code, 400)


@override_settings(DEMO_MODE=True, NOTIFICATION_FAKE_ROOT="")
class ResendTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("resend-owner")
        self.reviewer = account("resend-reviewer", "notifications.review")
        self.notice = record_result("topup.approved", uuid4(), self.owner.pk)
        self.stopped = Delivery.objects.get(notification=self.notice)
        self.client = APIClient()
        self.client.force_authenticate(self.reviewer)
        self.path = f"/api/v1/staff/deliveries/{self.stopped.pk}/resend/"

    def fail(self, outcome, times=1):
        with patch(
            "apps.notifications.dispatch.send_message", return_value=ChannelResult(outcome)
        ):
            for _ in range(times):
                Delivery.objects.filter(pk=self.stopped.pk).update(available_at=None)
                dispatch_delivery(self.stopped.pk)
        self.stopped.refresh_from_db()

    def resend(self, reason="The address was corrected"):
        return self.client.post(self.path, {"reason": reason}, format="json")

    def test_a_repaired_message_goes_out_and_the_reason_is_recorded(self):
        self.fail("permanent")
        self.assertEqual(self.stopped.state, "needs_review")
        type(self.owner).objects.filter(pk=self.owner.pk).update(email="fixed@example.test")
        self.assertEqual(self.resend().status_code, 200)
        audit = AuditEvent.objects.get(action="notification.resent")
        self.assertEqual(audit.actor, self.reviewer)
        self.assertEqual(audit.changes["reason"], "The address was corrected")
        with patch("apps.notifications.channels.get_connection") as connection:
            connection.return_value.send_messages.return_value = 1
            dispatch_delivery(self.stopped.pk)
            (message,) = connection.return_value.send_messages.call_args.args[0]
        self.assertEqual(message.to, ["fixed@example.test"])
        self.stopped.refresh_from_db()
        self.assertEqual((self.stopped.state, self.stopped.attempts), ("accepted", 2))
        self.assertEqual(self.resend().data["code"], "delivery_not_stopped")

    def test_exhausted_mail_gets_six_more_tries_with_the_same_gaps(self):
        self.fail("temporary", times=6)
        self.assertEqual((self.stopped.state, self.stopped.attempts), ("needs_review", 6))
        self.assertEqual(self.resend().status_code, 200)
        self.fail("temporary")
        self.assertEqual((self.stopped.state, self.stopped.attempts), ("pending", 7))
        gap = self.stopped.available_at - timezone.now()
        self.assertLessEqual(gap.total_seconds(), 60)
        self.fail("temporary", times=5)
        self.assertEqual((self.stopped.state, self.stopped.attempts), ("needs_review", 12))

    def test_an_unknown_result_must_be_matched_first(self):
        self.fail("unknown")
        Delivery.objects.filter(pk=self.stopped.pk).update(state="needs_review")
        self.assertEqual(self.resend().data["code"], "delivery_match_required")
        self.assertFalse(AuditEvent.objects.filter(action="notification.resent").exists())

    def test_invalid_mail_missing_reasons_and_other_staff_are_refused(self):
        self.fail("permanent")
        self.assertEqual(self.resend(" ").status_code, 400)
        type(self.owner).objects.filter(pk=self.owner.pk).update(is_banned=True)
        self.assertEqual(self.resend().data["code"], "delivery_no_longer_valid")
        with override_settings(DEMO_MODE=False, MONEY_EMAIL_ENABLED=False):
            self.assertEqual(self.resend().data["code"], "delivery_switched_off")
        StaffAccess.objects.filter(user=self.reviewer).update(grants=["finance"])
        self.assertEqual(self.resend().status_code, 403)
        self.stopped.refresh_from_db()
        self.assertEqual(self.stopped.state, "needs_review")
