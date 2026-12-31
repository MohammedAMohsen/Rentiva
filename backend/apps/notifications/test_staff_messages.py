"""Work that waits reaches whoever may do it, once, and never as an empty digest."""

from datetime import datetime, time, timedelta
from smtplib import SMTPException
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.core.mail import EmailMultiAlternatives
from django.test import override_settings
from django.utils import timezone

from apps.accounts.models import Profile, StaffAccess
from apps.accounts.staff_emails import invitation_message
from apps.accounts.staff_services import (
    accept_invitation,
    invitation_reference,
    invite_staff,
    set_staff_grants,
)
from apps.accounts.staff_tasks import send_staff_invitation
from apps.rentals.calendar import RentalCalendar
from apps.rentals.models import OperationalIssue, Unit
from apps.rentals.returns import receive_unit
from apps.rentals.tasks import scan_operational_issues
from apps.support.services import (
    assign_conversation,
    create_conversation,
    send_message,
    update_preferences,
)
from apps.wallet.balance_check import check_wallets
from apps.wallet.models import SettlementRevision, Wallet, WalletAlert
from apps.wallet.refund_destination_reviews import request_destination_review
from apps.wallet.refund_fixtures import refund_source
from apps.wallet.refund_processing import (
    recover_refund_attempt,
    reject_refund_part,
    start_refund_part,
)
from apps.wallet.refunds import preview_refund, request_refund
from apps.wallet.settlements import dispute_settlement, publish_settlement
from apps.wallet.tasks import flag_settlement_review
from apps.wallet.test_fixtures import account

from .dispatch import dispatch_delivery, scan_deliveries
from .message_fixtures import MessageCase, fund_wallet, minutes, save_sample
from .models import Delivery, Event, Notification
from .staff import (
    notify_staff,
    scan_failed_mail,
    scan_threatened_bookings,
    send_operations_summary,
)


def told(kind):
    return set(
        Notification.objects.filter(event__kind=kind).values_list("recipient__username", flat=True)
    )


class StaffCase(MessageCase):
    def digest(self, person):
        """Mail everything due for one employee at the next half hour."""
        waiting = Delivery.objects.filter(
            notification__recipient=person,
            notification__event__kind__startswith="staff.",
            state="pending",
        ).order_by("due_at", "pk")
        moment = max(row.due_at for row in waiting)
        before = len(mail.outbox)
        with (
            patch("apps.notifications.dispatch.timezone.now", return_value=moment),
            patch("apps.notifications.eligibility.timezone.now", return_value=moment),
        ):
            for identifier in list(waiting.values_list("pk", flat=True)):
                dispatch_delivery(identifier)
        sent = mail.outbox[before:]
        self.assertLessEqual(len(sent), 1)
        if sent:
            leader = Delivery.objects.filter(
                notification__recipient=person, state="accepted"
            ).latest("accepted_at")
            kind = leader.notification.event.kind.removeprefix("staff.")
            self.read(leader, f"staff.digest-{kind}")
        return sent

    def refund(self, amount=1000):
        refund_source(self.owner, self.finance, 5000, uuid4().hex[:8])
        preview = preview_refund(self.owner, amount)
        return request_refund(self.owner, uuid4().hex, preview["preview_id"])[0]


class FinanceNoticeTests(StaffCase):
    def test_one_digest_lists_the_waiting_work_with_amounts_and_links(self):
        refund = self.refund(1000)
        topup_id = uuid4()
        notify_staff(
            "staff.topup_waiting",
            topup_id,
            "finance",
            facts={"currency": "USD", "exponent": 2, "amount_minor": 7500},
        )
        with patch("apps.notifications.work.CHECKS", {}):
            first = Delivery.objects.get(
                notification__event__kind="staff.refund_waiting",
                notification__recipient=self.finance,
            )
            self.assertIn(first.due_at.minute, (0, 30))
            messages = self.read(self.group(first), "staff.digest-finance")
        self.assert_says(
            messages,
            both=[
                "10.00 USD",
                "75.00 USD",
                f"/staff/finance/refunds/{refund.pk}",
                f"/staff/finance/topups/{topup_id}",
            ],
            ar=["أعمال تنتظرك: 2", "استرداد ينتظر الإرسال", "تعبئة تنتظر المراجعة"],
            en=["Work waiting for you: 2", "A refund is waiting to be sent"],
        )
        self.assertEqual(messages["en"].to, [self.finance.email])
        # Staff mail names no customer and shows no bank account.
        self.assertNotIn(self.owner.email, messages["en"].body)
        self.assertNotIn("••••", messages["en"].body)

    def test_finished_or_read_work_sends_no_digest(self):
        refund = self.refund()
        reject_refund_part(self.finance, uuid4().hex, refund.parts.get().pk, "Closed account")
        self.assertEqual(self.digest(self.finance), [])
        self.assertEqual(
            Delivery.objects.get(notification__event__kind="staff.refund_waiting").state,
            "suppressed",
        )
        second = self.refund()
        Notification.objects.filter(event__resource_ref=second.pk).update(read_at=timezone.now())
        self.assertEqual(self.digest(self.finance), [])

    def test_a_withdrawn_grant_or_a_stopped_digest_sends_nothing(self):
        self.refund()
        StaffAccess.objects.filter(user=self.finance).update(grants=["operations"])
        self.assertEqual(self.digest(self.finance), [])
        StaffAccess.objects.filter(user=self.finance).update(grants=["finance"])
        self.refund()
        update_preferences(self.finance, staff_digest_email=False)
        self.assertEqual(self.digest(self.finance), [])

    def test_nobody_is_told_about_their_own_money(self):
        StaffAccess.objects.filter(user=self.owner).update(grants=["finance"])
        self.refund()
        self.assertEqual(told("staff.refund_waiting"), {"mail-finance"})

    def test_an_unknown_refund_and_an_unchecked_account_wait_for_finance(self):
        refund = self.refund(1000)
        part = refund.parts.get()
        start_refund_part(self.finance, uuid4().hex, part.pk)
        later = timezone.now() + minutes(20)
        with patch("apps.wallet.refund_processing.timezone.now", return_value=later):
            recover_refund_attempt(part.attempt.pk)
        fund_wallet(self.owner, self.finance, 3000)
        review, _ = request_destination_review(self.owner, 6500)
        (message,) = self.digest(self.finance)
        self.assertEqual(message.to, [self.finance.email])
        self.assertIn("10.00 USD", message.body)
        self.assertIn("65.00 USD", message.body)
        self.assertIn(f"/staff/finance/refunds/reviews/{review.pk}", message.body)

    def test_an_objection_and_an_ended_period_wait_for_finance(self):
        revision = self.book()
        (allocation,) = self.hand_over(revision)
        with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
            receive_unit(self.ops, revision.booking_id, allocation.pk)
            self.inspect(revision, allocation, result="damaged")
        claim = publish_settlement(
            self.finance,
            uuid4().hex,
            booking_id=revision.booking_id,
            allocation_id=allocation.pk,
            expected_revision=0,
            reason="Screen",
            lines=[{"kind": "damaged", "amount_minor": 800, "rationale": "Invoice"}],
        )
        dispute_settlement(
            self.owner,
            uuid4().hex,
            claim.case_id,
            expected_revision=1,
            reason="Private words",
            lines=[{"line_id": claim.lines.get().pk, "amount_minor": 500}],
        )
        with patch(
            "apps.wallet.tasks.timezone.now", return_value=claim.deadline_exclusive_at
        ):
            flag_settlement_review(str(claim.case_id))
            flag_settlement_review(str(claim.case_id))
        self.assertTrue(SettlementRevision.objects.get(pk=claim.pk).review_due)
        (message,) = self.digest(self.finance)
        self.assertIn("5.00 USD", message.body)
        self.assertIn("8.00 USD", message.body)
        self.assertNotIn("Private words", message.body)


class WalletDifferenceTests(StaffCase):
    def setUp(self):
        super().setUp()
        self.wallet = fund_wallet(self.owner, self.finance, 5000)

    def check(self):
        with self.assertLogs("apps.wallet", "ERROR"):
            check_wallets()

    def alerts(self):
        return Event.objects.filter(kind="staff.wallet_difference").count()

    def test_a_difference_is_mailed_at_once_with_both_values(self):
        Wallet.objects.filter(pk=self.wallet.pk).update(available_minor=5100)
        self.check()
        delivery = self.delivery("staff.wallet_difference", self.finance)
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["51.00 USD", "50.00 USD", str(self.wallet.pk)],
            ar=["محفظة لا تطابق حركاتها", "الرصيد المتاح"],
            en=["A wallet does not match its movements", "Available balance"],
        )
        self.assertNotIn(self.owner.email, messages["en"].body)
        self.assertEqual(told("staff.wallet_difference"), {"mail-finance"})
        self.assertLessEqual(delivery.due_at, timezone.now())
        self.assertEqual(self.send(delivery).to, [self.finance.email])
        self.assertEqual(Wallet.objects.get(pk=self.wallet.pk).available_minor, 5100)

    def test_a_known_difference_is_not_repeated_but_a_new_or_returning_one_is(self):
        Wallet.objects.filter(pk=self.wallet.pk).update(available_minor=5100)
        self.check()
        self.check()
        # An ordinary movement shifts both values and keeps the same difference.
        fund_wallet(self.owner, self.finance, 700)
        Wallet.objects.filter(pk=self.wallet.pk).update(available_minor=5800)
        self.check()
        self.assertEqual(self.alerts(), 1)
        Wallet.objects.filter(pk=self.wallet.pk).update(available_minor=5900)
        self.check()
        self.assertEqual(self.alerts(), 2)
        Wallet.objects.filter(pk=self.wallet.pk).update(available_minor=5700)
        with self.assertNoLogs("apps.wallet", "ERROR"):
            check_wallets()
        self.assertFalse(WalletAlert.objects.filter(closed_at__isnull=True).exists())
        Wallet.objects.filter(pk=self.wallet.pk).update(available_minor=5900)
        self.check()
        self.assertEqual(self.alerts(), 3)

    def test_an_unchecked_wallet_and_a_late_finance_team_are_still_reported(self):
        StaffAccess.objects.filter(user=self.finance).update(grants=[])
        with patch("apps.wallet.balance_check.check_wallet", side_effect=RuntimeError("secret")):
            self.check()
            self.assertEqual(self.alerts(), 0)
            StaffAccess.objects.filter(user=self.finance).update(grants=["finance"])
            self.check()
        messages = self.read(
            self.delivery("staff.wallet_difference", self.finance), "staff.wallet_unchecked"
        )
        self.assert_says(messages, ar=["تعذّر فحص"], en=["could not be checked"])
        self.assertNotIn("secret", messages["en"].body)


class OperationsNoticeTests(StaffCase):
    def threaten(self):
        Unit.objects.filter(model=self.model).update(physical_state=Unit.State.MAINTENANCE)

    def test_bookings_late_equipment_and_overdue_inspections_reach_operations(self):
        revision = self.book(quantity=2)
        allocations = self.hand_over(revision)
        late = revision.due_at + timedelta(hours=2)
        with (
            patch("apps.rentals.tasks.timezone.now", return_value=late),
            patch("apps.rentals.returns.timezone.now", return_value=late),
            patch("apps.notifications.staff.timezone.now", return_value=late),
        ):
            scan_operational_issues()
            scan_operational_issues()
        # Two late units of one booking make one notice for the team.
        self.assertEqual(Event.objects.filter(kind="staff.booking_late").count(), 1)
        self.assertEqual(told("staff.booking_late"), {"mail-operations"})
        self.assertEqual(told("staff.booking_confirmed"), {"mail-operations"})
        with patch("apps.notifications.work.timezone.now", return_value=late):
            (message,) = self.digest(self.ops)
        self.assertIn(f"/staff/bookings/{revision.booking_id}", message.body)
        with patch("apps.rentals.returns.timezone.now", return_value=late):
            for allocation in allocations:
                receive_unit(self.ops, revision.booking_id, allocation.pk)
        overdue = late + timedelta(days=5)
        with (
            patch("apps.rentals.tasks.timezone.now", return_value=overdue),
            patch("apps.rentals.returns.timezone.now", return_value=overdue),
            patch("apps.notifications.staff.timezone.now", return_value=overdue),
        ):
            scan_operational_issues()
        self.assertEqual(
            OperationalIssue.objects.filter(kind="inspection_overdue").count(), 2
        )
        self.assertEqual(Event.objects.filter(kind="staff.inspection_overdue").count(), 1)

    def test_a_threatened_booking_joins_the_digest_then_becomes_urgent(self):
        revision = self.book(offset=5)
        self.threaten()
        scan_threatened_bookings()
        scan_threatened_bookings()
        self.assertEqual(Event.objects.filter(kind="staff.booking_at_risk").count(), 1)
        self.assertFalse(Event.objects.filter(kind="staff.booking_at_risk_urgent").exists())
        near = revision.pickup_at - timedelta(hours=24)
        with patch("apps.notifications.staff.timezone.now", return_value=near):
            scan_threatened_bookings()
            scan_threatened_bookings()
        delivery = self.delivery("staff.booking_at_risk_urgent", self.ops)
        # It is due the moment it was found, and does not wait for the half hour.
        self.assertEqual(delivery.due_at, near)
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["09:00", f"/staff/bookings/{revision.booking_id}"],
            ar=["حجز موعده خلال يوم يحتاج تدخلك"],
            en=["A booking within a day needs your attention"],
        )
        self.assertEqual(self.send(delivery).to, [self.ops.email])
        # The customer is not worried: the shop may still solve it.
        self.assertFalse(
            Notification.objects.filter(
                recipient=self.owner, event__kind__contains="at_risk"
            ).exists()
        )

    def test_a_repaired_booking_sends_no_urgent_notice(self):
        revision = self.book(offset=5)
        self.threaten()
        scan_threatened_bookings()
        Unit.objects.filter(model=self.model).update(physical_state=Unit.State.READY)
        near = revision.pickup_at - timedelta(hours=24)
        with patch("apps.notifications.staff.timezone.now", return_value=near):
            scan_threatened_bookings()
        self.assertFalse(Event.objects.filter(kind="staff.booking_at_risk_urgent").exists())

    def test_the_morning_summary_goes_once_and_never_empty(self):
        calendar = RentalCalendar.from_configuration(self.version.configuration)
        revision = self.book(offset=5)
        day = revision.pickup_at.astimezone(calendar.zone).date() - timedelta(days=1)

        def at(hour, date=day):
            moment = datetime.combine(date, time(hour), calendar.zone)
            with patch("apps.notifications.staff.timezone.now", return_value=moment):
                return send_operations_summary()

        self.assertFalse(at(9, day - timedelta(days=1)))
        self.assertFalse(at(7))
        self.assertTrue(at(8))
        self.assertFalse(at(9))
        delivery = self.delivery("staff.daily_operations", self.ops)
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["09:00", f"/staff/bookings/{revision.booking_id}"],
            ar=["استلام الغد"],
            en=["Pickups tomorrow"],
        )
        self.assertEqual(self.send(delivery).to, [self.ops.email])


class SupportNoticeTests(StaffCase):
    def test_messages_reach_the_agent_or_whoever_assigns_and_do_not_pile_up(self):
        agent = account("mail-agent", "support")
        manager = account("mail-assigner", "support.assign")
        conversation = create_conversation(self.owner)
        for number in range(3):
            send_message(self.owner, conversation.pk, f"m{number}", "Private words")
        self.assertEqual(told("staff.support_new"), {"mail-assigner"})
        self.assertEqual(Event.objects.filter(kind="staff.support_new").count(), 1)
        (message,) = self.digest(manager)
        self.assertEqual(message.to, [manager.email])
        self.assertNotIn("Private words", message.body)
        assign_conversation(manager, conversation.pk, agent.pk)
        send_message(self.owner, conversation.pk, "m4", "Private words")
        self.assertEqual(told("staff.support_message"), {"mail-agent"})
        self.assertEqual(Event.objects.filter(kind="staff.support_message").count(), 1)
        # Answered before the half hour: nothing waits any more.
        send_message(agent, conversation.pk, "answer", "Answer")
        self.assertEqual(self.digest(agent), [])


class TeamNoticeTests(StaffCase):
    def test_an_employee_learns_which_grants_changed(self):
        employee = account("mail-employee", "support")
        set_staff_grants(self.manager, employee.pk, ["finance"])
        delivery = self.delivery("staff.grants_changed", employee)
        messages = self.read(delivery)
        self.assert_says(messages, ar=["المالية", "الدعم"], en=["Finance", "Support"])
        self.assertEqual(self.send(delivery).to, [employee.email])
        set_staff_grants(self.manager, employee.pk, ["finance"])
        self.assertEqual(Event.objects.filter(kind="staff.grants_changed").count(), 1)

    def test_accepting_an_invitation_confirms_the_new_grants(self):
        person = account("mail-joining")
        invitation = invite_staff(self.manager, person.email, ["support"])
        accept_invitation(person, invitation_reference(invitation))
        self.assertEqual(told("staff.grants_changed"), {"mail-joining"})

    def test_an_invitation_is_written_in_the_language_of_a_known_person(self):
        person = account("mail-invited")
        invitation = invite_staff(self.manager, person.email, ["support"])
        for language, subject in (("ar", "دعوة"), ("en", "Rentiva staff invitation")):
            Profile.objects.filter(user=person).update(preferred_language=language)
            title, text, html = invitation_message(invitation, "one-time-reference")
            message = EmailMultiAlternatives(title, text, to=[invitation.email])
            message.attach_alternative(html, "text/html")
            save_sample("staff.invitation", language, message)
            self.assertIn(subject, title)
            self.assertIn("/staff/invitation", text)
            self.assertNotIn("/api/", text + html)

    def test_a_failed_invitation_reaches_the_team_manager(self):
        invitation = invite_staff(self.manager, "new-colleague@example.test", ["support"])
        with (
            patch("apps.accounts.staff_tasks.BrandedEmail.send", side_effect=SMTPException),
            self.assertLogs("apps.accounts", "WARNING"),
        ):
            send_staff_invitation(invitation.pk)
        self.assertEqual(told("staff.invitation_failed"), {"mail-manager"})
        (message,) = self.digest(self.manager)
        self.assertIn("new-colleague@example.test", message.body)


class FailedMailTests(StaffCase):
    def setUp(self):
        super().setUp()
        self.reviewer = account("mail-reviewer", "notifications.review")

    def stop(self, count):
        for _ in range(count):
            event = Event.objects.create(kind="topup.approved", resource_ref=uuid4())
            notice = Notification.objects.create(event=event, recipient=self.owner)
            Delivery.objects.create(
                notification=notice,
                channel="email",
                due_at=timezone.now(),
                state="needs_review",
                outcome="permanent",
            )

    def alerts(self):
        return Event.objects.filter(kind="staff.mail_review")

    def test_one_notice_counts_all_stopped_mail_and_repeats_only_for_new_failures(self):
        self.stop(3)
        with patch("apps.notifications.dispatch.publish_delivery"):
            scan_deliveries()
            scan_deliveries()
        self.assertEqual(self.alerts().get().facts, {"count": 3})
        self.assertEqual(told("staff.mail_review"), {"mail-reviewer"})
        self.stop(1)
        scan_failed_mail()
        self.assertEqual(self.alerts().count(), 1)
        with patch(
            "apps.notifications.staff.timezone.now", return_value=timezone.now() + minutes(31)
        ):
            scan_failed_mail()
            self.assertEqual(self.alerts().latest("pk").facts, {"count": 1})
        (message,) = self.digest(self.reviewer)
        self.assertEqual(message.to, [self.reviewer.email])

    def test_a_failed_alert_does_not_announce_itself(self):
        self.stop(1)
        scan_failed_mail()
        Delivery.objects.filter(notification__event__kind="staff.mail_review").update(
            state="needs_review"
        )
        with patch(
            "apps.notifications.staff.timezone.now", return_value=timezone.now() + minutes(31)
        ):
            scan_failed_mail()
        self.assertEqual(self.alerts().count(), 1)


@override_settings(DEMO_MODE=False)
class SwitchTests(StaffCase):
    def notice(self, kind="staff.wallet_difference"):
        notify_staff(kind, uuid4(), "finance", facts={"count": 0, "wallets": []})
        return Delivery.objects.latest("pk")

    @override_settings(STAFF_EMAIL_ENABLED=False)
    def test_a_switch_opened_later_never_mails_old_events(self):
        old = self.notice()
        self.assertFalse(old.switched_on)
        with override_settings(STAFF_EMAIL_ENABLED=True):
            dispatch_delivery(old.pk)
            new = self.notice()
            self.send(new)
        old.refresh_from_db()
        self.assertEqual((old.state, old.attempts), ("pending", 0))
        # The bell does not depend on a mail switch.
        self.assertTrue(Notification.objects.filter(pk=old.notification_id).exists())
