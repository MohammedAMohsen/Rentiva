"""Every customer event mails the right person the right amount, in both languages."""

from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.test import override_settings
from django.utils import timezone, translation

from apps.accounts.closure import close_account
from apps.accounts.models import Profile
from apps.rentals.booking_fixtures import fund_wallet, next_rental_day
from apps.rentals.changes import commit_change, company_inability, mark_no_show, preview_change
from apps.rentals.returns import receive_unit, update_unit_issue
from apps.support.services import assign_conversation, create_conversation, send_message
from apps.wallet.models import RefundDestination, TopUpRequest, Wallet
from apps.wallet.refund_destination_reviews import authorize_destination_review
from apps.wallet.refund_destinations import verify_refund_destination
from apps.wallet.refund_fixtures import refund_source
from apps.wallet.refund_processing import (
    match_refund_part,
    reject_refund_part,
    report_refund_part,
    start_refund_part,
)
from apps.wallet.refunds import preview_refund, request_refund
from apps.wallet.services import correct_topup
from apps.wallet.settlements import decide_settlement, dispute_settlement, publish_settlement
from apps.wallet.test_fixtures import account

from .formatting import local_deadline
from .message_fixtures import MessageCase, minutes
from .models import Delivery, Event, Notification, Receipt, Reminder, SecurityMessage
from .reminders import emit_reminder
from .security import record_security
from .services import record_result


def receipt_number(kind):
    return Receipt.objects.get(event__kind=kind).number


class TopUpMessageTests(MessageCase):
    def topup(self, amount=12500):
        fund_wallet(self.owner, self.finance, amount)
        return TopUpRequest.objects.latest("pk")

    def test_approval_carries_the_amount_reference_and_balance_after_it(self):
        self.topup(1000)
        topup = self.topup()
        record_result("topup.approved", topup.public_id, self.owner.pk)
        # A later deposit must not change what the receipt says.
        fund_wallet(self.owner, self.finance, 99900)
        delivery = self.delivery("topup.approved")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=[
                "125.00 USD",
                "135.00 USD",
                topup.submitted_reference,
                receipt_number("topup.approved"),
                f"/account/wallet/topups/{topup.public_id}",
            ],
            ar=["اعتُمدت تعبئتك", "الرصيد المتاح بعد العملية"],
            en=["Your top-up was approved", "Available balance after this"],
        )
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_rejection_gives_the_reason_and_no_receipt_number(self):
        topup = self.topup()
        TopUpRequest.objects.filter(pk=topup.pk).update(rejection_reason="Unreadable <proof>")
        topup.refresh_from_db()
        record_result("topup.rejected", topup.public_id, self.owner.pk)
        messages = self.read(self.delivery("topup.rejected"))
        self.assert_says(messages, both=["125.00 USD"], ar=["السبب"], en=["Reason"])
        self.assertIn("Unreadable <proof>", messages["en"].body)
        self.assertIn("Unreadable &lt;proof&gt;", messages["en"].alternatives[0].content)
        self.assertFalse(Receipt.objects.exists())

    def test_correction_shows_what_was_taken_back_and_what_was_already_used(self):
        topup = self.topup(2000)
        self.book(funds=0)
        correct_topup(self.finance, topup.public_id, "Credited to the wrong customer")
        messages = self.read(self.delivery("topup.corrected"))
        self.assert_says(
            messages,
            both=["20.00 USD", "9.00 USD", "11.00 USD", "0.00 USD", "Credited to the wrong"],
            ar=["المبلغ المسحوب", "لم يُسحب"],
            en=["Taken back", "Not taken back"],
        )

    def test_a_submitted_request_is_in_the_bell_only(self):
        topup = self.topup()
        record_result("topup.submitted", topup.public_id, self.owner.pk)
        self.assertTrue(Notification.objects.filter(event__kind="topup.submitted").exists())
        self.assertFalse(
            Delivery.objects.filter(notification__event__kind="topup.submitted").exists()
        )


class BookingMessageTests(MessageCase):
    def test_confirmation_shows_the_balance_after_it_and_a_receipt_number(self):
        revision = self.book(funds=5000)
        delivery = self.delivery("booking.confirmed")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=[
                "2.00 USD",
                "9.00 USD",
                "39.00 USD",
                receipt_number("booking.confirmed"),
                f"/account/bookings/{revision.booking_id}",
            ],
            ar=["تم تأكيد حجزك", "كاميرا سينمائية"],
            en=["Your booking is confirmed", "Cinema camera"],
        )
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def change(self, revision, kind, requested):
        preview = preview_change(
            self.owner, revision.booking_id, revision.sequence, kind, requested
        )
        return commit_change(self.owner, revision.booking_id, preview.pk, uuid4().hex)[0]

    def test_an_amendment_shows_the_added_rent_and_balance(self):
        revision = self.book()
        changed = self.change(revision, "amend", {"end_date": str(next_rental_day(8))})
        added = (changed.rent_minor - revision.rent_minor) / 100
        balance = Wallet.objects.get(owner=self.owner).available_minor / 100
        messages = self.read(self.delivery("booking.changed"))
        self.assert_says(
            messages,
            both=[f"{added:.2f} USD", f"{balance:.2f} USD", receipt_number("booking.changed")],
        )

    def test_a_cancellation_shows_what_returned(self):
        revision = self.book()
        self.change(revision, "cancel", {})
        messages = self.read(self.delivery("booking.cancelled"))
        self.assert_says(
            messages,
            both=["11.00 USD", "50.00 USD", receipt_number("booking.cancelled")],
            ar=["تم إلغاء حجزك", "بناءً على طلبك"],
            en=["Your booking was cancelled", "at your request"],
        )

    def test_a_no_show_is_a_receipt_with_the_fee(self):
        revision = self.book()
        revision.booking.refresh_from_db()
        late = revision.booking.no_show_at + minutes(1)
        with patch("apps.rentals.changes.timezone.now", return_value=late):
            self.assertTrue(mark_no_show(revision.booking_id, 1))
        delivery = self.delivery("booking.no_show")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["2.00 USD", "9.00 USD", "48.00 USD", receipt_number("booking.no_show")],
            ar=["أُغلق حجزك لعدم الاستلام"],
            en=["Your booking was closed because it was not picked up"],
        )
        # Nobody cancelled it, so the receipt must not say so.
        self.assertNotIn("الملغاة", messages["ar"].body)
        self.assertNotIn("الإلغاء", messages["ar"].body)
        self.assertNotIn("ancel", messages["en"].body)
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_a_company_cancellation_returns_everything(self):
        revision = self.book()
        line = str(revision.lines.get().line_key)
        company_inability(
            self.ops,
            revision.booking_id,
            1,
            {"quantities": {line: 0}, "reason": "Private dispatch note"},
            uuid4().hex,
        )
        messages = self.read(self.delivery("booking.company_inability"))
        self.assert_says(
            messages,
            both=["11.00 USD", "50.00 USD"],
            ar=["تعذّر علينا توفير حجزك", "نعتذر منك"],
            en=["We could not provide your booking"],
        )
        self.assertNotIn("بناءً على طلبك", messages["ar"].body)
        self.assertNotIn("Private dispatch note", messages["en"].body)

    def test_an_extension_shows_the_added_rent(self):
        revision = self.book()
        self.hand_over(revision)
        extended = self.change(revision, "extend", {"end_date": str(next_rental_day(8))})
        added = (extended.rent_minor - revision.rent_minor) / 100
        messages = self.read(self.delivery("booking.extended"))
        self.assert_says(
            messages, both=[f"{added:.2f} USD", receipt_number("booking.extended")]
        )
        # Equipment already handed over cannot be cancelled for free.
        self.assertNotIn("مهلة إلغاء", messages["ar"].body)


class HandoverMessageTests(MessageCase):
    def test_handover_lists_the_equipment_and_the_return_deadline(self):
        revision = self.book()
        self.hand_over(revision)
        delivery = self.delivery("booking.handed_over")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["9.00 USD", "Case", "Charger", "16:00"],
            ar=["كاميرا سينمائية", "آخر موعد للإرجاع"],
            en=["Cinema camera", "Return deadline"],
        )
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_one_message_covers_every_unit_returned_and_inspected_together(self):
        revision = self.book(quantity=2)
        allocations = self.hand_over(revision)
        with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
            for allocation in allocations:
                receive_unit(self.ops, revision.booking_id, allocation.pk)
            self.inspect(revision, allocations[0])
            self.inspect(
                revision, allocations[1], result="damaged", customer_note="Cracked screen"
            )
        waiting = Delivery.objects.filter(
            notification__event__kind__startswith="booking.unit_", state="pending"
        ).order_by("due_at", "pk")
        self.assertEqual(waiting.count(), 4)
        first = waiting[0]
        self.assertGreater(first.due_at, timezone.now() + minutes(9))
        messages = self.read(self.group(first), "booking.units-grouped")
        self.assertFalse(waiting.all().exists())
        self.assertEqual(Delivery.objects.filter(grouped_into=first).count(), 3)
        # One unit was clear, so its deposit alone came back.
        self.assert_says(
            messages,
            both=["9.00 USD", "Cracked screen"],
            ar=["سُجّل تلف", "أُرجعت بحالة جيدة", "الضمان المحرر"],
            en=["Damage recorded", "Returned in good condition", "Deposit released"],
        )
        self.assertNotIn("Private shelf note", messages["en"].body)

    def test_a_single_returned_unit_and_its_inspection_name_themselves(self):
        revision = self.book()
        (allocation,) = self.hand_over(revision)
        with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
            receive_unit(self.ops, revision.booking_id, allocation.pk)
            messages = self.read(self.delivery("booking.unit_returned"))
            self.assert_says(
                messages, ar=["كاميرا سينمائية"], en=["Cinema camera", "We will inspect it"]
            )
            self.send(self.delivery("booking.unit_returned"))
            self.inspect(revision, allocation)
        messages = self.read(self.delivery("booking.unit_inspected"))
        self.assert_says(messages, both=["9.00 USD", "48.00 USD"])
        self.send(self.delivery("booking.unit_inspected"))

    def test_a_group_is_fixed_after_the_first_attempt(self):
        revision = self.book(quantity=2)
        allocations = self.hand_over(revision)
        with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
            receive_unit(self.ops, revision.booking_id, allocations[0].pk)
            first = self.group(self.delivery("booking.unit_returned"))
            Delivery.objects.filter(pk=first.pk).update(state="pending")
            first.history.update(outcome="temporary")
            receive_unit(self.ops, revision.booking_id, allocations[1].pk)
        self.send(Delivery.objects.get(pk=first.pk))
        self.assertFalse(Delivery.objects.filter(grouped_into=first).exists())

    def test_late_equipment_shows_the_deadline_and_the_daily_fee(self):
        revision = self.book()
        (allocation,) = self.hand_over(revision)
        late = revision.due_at + timedelta(hours=2)
        with patch("apps.rentals.returns.timezone.now", return_value=late):
            update_unit_issue(allocation.pk, "late")
        delivery = self.delivery("booking.late")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["2.00 USD", "16:00"],
            ar=["معداتك متأخرة", "رسم التأخر"],
            en=["Your equipment is late", "Late fee"],
        )
        self.assertEqual(self.send(delivery).to, [self.owner.email])


class ClaimMessageTests(MessageCase):
    def damaged(self):
        revision = self.book()
        (allocation,) = self.hand_over(revision)
        with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
            receive_unit(self.ops, revision.booking_id, allocation.pk)
            self.inspect(revision, allocation, result="damaged")
        return revision, allocation

    def publish(self, amount=1200):
        revision, allocation = self.damaged()
        return publish_settlement(
            self.finance,
            uuid4().hex,
            booking_id=revision.booking_id,
            allocation_id=allocation.pk,
            expected_revision=0,
            reason="Screen replacement",
            lines=[{"kind": "damaged", "amount_minor": amount, "rationale": "Repair invoice"}],
        )

    def dispute(self, claim, amount):
        return dispute_settlement(
            self.owner,
            uuid4().hex,
            claim.case_id,
            expected_revision=1,
            reason="It was already cracked",
            lines=[{"line_id": claim.lines.get().pk, "amount_minor": amount}],
        )

    def decide(self, claim, amount, disputes=()):
        with patch(
            "apps.wallet.settlements.timezone.now", return_value=claim.deadline_exclusive_at
        ):
            return decide_settlement(
                self.finance,
                uuid4().hex,
                claim.case_id,
                expected_revision=1,
                assessed_minor=amount,
                rationale="Reviewed the photos",
                resolved_disputes=list(disputes),
            )

    def test_a_claim_shows_its_lines_the_held_part_and_the_deadline(self):
        claim = self.publish()
        delivery = self.delivery("settlement.published")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=[
                "12.00 USD",
                "9.00 USD",
                "3.00 USD",
                "Repair invoice",
                "Screen replacement",
                receipt_number("settlement.published"),
                f"/account/bookings/{claim.case.booking_id}",
            ],
        )
        for language, message in messages.items():
            with translation.override(language):
                self.assertIn(
                    local_deadline(claim.deadline_exclusive_at, claim.timezone), message.body
                )
            self.assertNotIn("00:00", message.body)
        self.assertIn("حتى نهاية يوم", messages["ar"].body)
        self.assertIn("until the end of", messages["en"].body)
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_an_objection_shows_the_amount_and_what_was_released(self):
        claim = self.publish(800)
        self.dispute(claim, 500)
        messages = self.read(self.delivery("settlement.disputed"))
        self.assert_says(
            messages,
            both=["8.00 USD", "5.00 USD", "3.00 USD", "It was already cracked"],
            ar=["استلمنا اعتراضك"],
            en=["We received your objection"],
        )

    def test_a_decision_shows_what_was_taken_released_and_still_due(self):
        claim = self.publish()
        self.decide(claim, 1000)
        delivery = self.delivery("settlement.decided")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["10.00 USD", "9.00 USD", "1.00 USD", "Reviewed the photos"],
            ar=["المخصوم من الضمان", "المتبقي عليك"],
            en=["Taken from the deposit", "Still due from you"],
        )
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_the_last_day_to_object_is_reminded(self):
        claim = self.publish()
        reminder = Reminder.objects.get(settlement_revision=claim)
        with patch("apps.notifications.reminders.timezone.now", return_value=reminder.due_at):
            emit_reminder(reminder.pk)
        messages = self.read(self.delivery("reminder.objection"))
        self.assert_says(
            messages,
            both=["12.00 USD", f"/account/bookings/{claim.case.booking_id}"],
            ar=["حتى نهاية يوم"],
            en=["until the end of"],
        )
        self.assertNotIn("00:00", messages["ar"].body + messages["en"].body)


class RefundMessageTests(MessageCase):
    def request(self, amount=1000):
        self.source, self.destination = refund_source(self.owner, self.finance, 5000, "mail")
        preview = preview_refund(self.owner, amount)
        refund, _ = request_refund(self.owner, uuid4().hex, preview["preview_id"])
        return refund, refund.parts.get()

    def match(self, part, outcome):
        return match_refund_part(
            self.finance,
            uuid4().hex,
            part.pk,
            send_reference=part.attempt.send_reference,
            amount_minor=part.amount_minor,
            currency="USD",
            destination_id=part.destination_id,
            outcome=outcome,
            verification_reference=f"match-{outcome}",
            reason="Internal matching note",
        )

    def test_a_request_reserves_the_amount_and_masks_the_account(self):
        refund, _ = self.request()
        delivery = self.delivery("refund.requested")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=[
                "10.00 USD",
                "40.00 USD",
                "••••" + self.destination.account[-4:],
                receipt_number("refund.requested"),
                f"/account/wallet/refunds/{refund.pk}",
            ],
        )
        self.assertNotIn(self.destination.account, messages["en"].body)
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_sending_is_in_the_bell_and_completion_is_mailed(self):
        refund, part = self.request()
        start_refund_part(self.finance, uuid4().hex, part.pk)
        report_refund_part(self.finance, uuid4().hex, part.pk, "sent")
        part.refresh_from_db()
        self.assertFalse(Delivery.objects.filter(notification__event__kind="refund.sent").exists())
        self.match(part, "complete")
        messages = self.read(self.delivery("refund.complete"))
        self.assert_says(
            messages,
            both=[
                "10.00 USD",
                "40.00 USD",
                str(part.attempt.send_reference),
                receipt_number("refund.complete"),
                f"/account/wallet/refunds/{refund.pk}",
            ],
        )
        self.assertNotIn("Internal matching note", messages["en"].body)

    def test_a_rejection_returns_the_amount_and_gives_the_reason(self):
        _, part = self.request()
        reject_refund_part(self.finance, uuid4().hex, part.pk, "The account is closed")
        messages = self.read(self.delivery("refund.rejected"))
        self.assert_says(messages, both=["10.00 USD", "50.00 USD", "The account is closed"])

    def test_a_changed_account_asks_the_customer_once(self):
        refund, part = self.request()
        for number in (1, 2):
            current = RefundDestination.objects.filter(payee=self.destination.payee).first()
            verify_refund_destination(
                self.finance,
                self.source.pk,
                transfer_reference=self.source.transfer.canonical_reference,
                payer_reference=self.destination.payee.payer_reference,
                account=f"test-new-{number}",
                verification_reference=f"changed-{number}",
                reason="Private verification note",
                expected_version=current.version,
            )
        part.refresh_from_db()
        self.assertEqual(part.state, "needs_consent")
        # The second change found the refund already waiting for the customer.
        delivery = self.delivery("refund.needs_consent")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["10.00 USD", f"/account/wallet/refunds/{refund.pk}"],
            ar=["استردادك يحتاج موافقتك"],
            en=["Your refund needs your approval"],
        )
        self.assertNotIn("Private verification note", messages["en"].body)
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_an_approved_plan_that_stopped_asks_the_customer_again(self):
        known, destination = refund_source(self.owner, self.finance, 2000, "known")
        fund_wallet(self.owner, self.finance, 1000)
        preview = preview_refund(self.owner, 2500)
        review, _ = authorize_destination_review(self.owner, preview["authorization_preview_id"])
        verify_refund_destination(
            self.finance,
            known.pk,
            transfer_reference=known.transfer.canonical_reference,
            payer_reference=destination.payee.payer_reference,
            account="test-replaced",
            verification_reference="replaced",
            reason="Private verification note",
            expected_version=1,
        )
        delivery = self.delivery("refund.plan_changed")
        messages = self.read(delivery)
        self.assert_says(
            messages,
            both=["25.00 USD", f"/account/wallet/refunds/reviews/{review.pk}"],
            ar=["تغيّر حساب الاستلام"],
            en=["The destination account changed"],
        )
        self.assertEqual(self.send(delivery).to, [self.owner.email])


class ReminderMessageTests(MessageCase):
    def remind(self, kind):
        reminder = Reminder.objects.get(kind=kind, cancelled_at__isnull=True)
        with (
            patch("apps.notifications.reminders.timezone.now", return_value=reminder.due_at),
            patch("apps.notifications.dispatch.wake_delivery"),
        ):
            emit_reminder(reminder.pk)
        return self.delivery(f"reminder.{kind}")

    def test_pickup_shows_the_local_window(self):
        revision = self.book()
        messages = self.read(self.remind("pickup"))
        self.assert_says(
            messages, both=["09:00", "12:00", f"/account/bookings/{revision.booking_id}"]
        )

    def test_return_lists_what_is_still_out(self):
        revision = self.book()
        self.hand_over(revision)
        delivery = self.remind("return_2")
        messages = self.read(delivery)
        self.assert_says(messages, both=["16:00"], ar=["كاميرا سينمائية"], en=["Cinema camera"])

    def test_the_longer_return_reminder_has_its_own_title(self):
        revision = self.book()
        self.hand_over(revision)
        event = Event.objects.create(
            kind="reminder.return_24",
            resource_ref=revision.booking_id,
            facts={
                "zone": "Asia/Gaza",
                "due_at": revision.due_at.isoformat(),
                "items": [{"names": self.model.names, "slug": self.model.slug}],
            },
        )
        notice = Notification.objects.create(event=event, recipient=self.owner)
        delivery = Delivery.objects.create(
            notification=notice, channel="email", due_at=timezone.now()
        )
        self.assert_says(self.read(delivery), both=["16:00"])


class AccountAndSupportMessageTests(MessageCase):
    def test_a_reply_is_announced_without_its_text(self):
        agent = account("mail-agent", "support")
        manager = account("mail-assigner", "support.assign")
        conversation = create_conversation(self.owner)
        assign_conversation(manager, conversation.pk, agent.pk)
        send_message(agent, conversation.pk, "reply", "Private words")
        delivery = self.delivery("support.reply")
        messages = self.read(delivery)
        self.assert_says(
            messages, ar=["رد عليك فريق الدعم"], en=["The support team replied to you"]
        )
        self.assertNotIn("Private words", messages["en"].body)
        self.assertEqual(self.send(delivery).to, [self.owner.email])

    def test_account_messages_open_site_pages(self):
        self.owner.pending_email = "next@example.test"
        self.owner.pending_email_set_at = timezone.now()
        self.owner.save()
        for kind in (
            "activation",
            "reset_password",
            "password_changed",
            "change_email",
            "email_change_requested",
        ):
            with self.subTest(kind=kind):
                values = {}
                if kind == "email_change_requested":
                    values = {"old_email": self.owner.email, "new_email": "next@example.test"}
                delivery = record_security(self.owner.pk, kind, enqueue=False, **values)
                messages = self.read(delivery)
                expected = "next@example.test" if kind == "change_email" else self.owner.email
                self.assertEqual(messages["en"].to, [expected])

    def test_closing_an_account_tells_the_address_it_had(self):
        address = self.owner.email
        self.owner.set_password("ClosingPass123")
        self.owner.save()
        Profile.objects.filter(user=self.owner).update(preferred_language="en")
        self.owner.refresh_from_db()
        close_account(self.owner, "ClosingPass123")
        self.owner.refresh_from_db()
        self.assertNotEqual(self.owner.email, address)
        delivery = self.delivery("security.account_closed")
        self.assertEqual(delivery.language, "en")
        messages = self.read(delivery)
        self.assert_says(messages, ar=["أُغلق حسابك"], en=["was closed at your request"])
        self.assertEqual(messages["en"].to, [address])
        delivery.refresh_from_db()
        self.assertEqual(self.send(delivery).to, [address])
        # The address is forgotten as soon as the message is out.
        self.assertEqual(SecurityMessage.objects.get(kind="account_closed").recipient, "")

    def test_an_unsent_closing_message_forgets_the_address_after_a_week(self):
        from .tasks import forget_closed_addresses

        self.owner.set_password("ClosingPass123")
        self.owner.save()
        close_account(self.owner, "ClosingPass123")
        message = SecurityMessage.objects.filter(kind="account_closed")
        self.assertEqual(forget_closed_addresses(), 0)
        message.update(created_at=timezone.now() - timedelta(days=8))
        self.assertEqual(forget_closed_addresses(), 1)
        self.assertEqual(message.get().recipient, "")


class FactsAreFrozenTests(MessageCase):
    @override_settings(MONEY_EMAIL_ENABLED=True)
    def test_closing_an_account_clears_the_words_saved_for_it(self):
        self.owner.set_password("ClosingPass123")
        self.owner.save()
        fund_wallet(self.owner, self.finance, 500)
        topup = TopUpRequest.objects.latest("pk")
        record_result("topup.approved", topup.public_id, self.owner.pk)
        correct_topup(self.finance, topup.public_id, "Wrong customer")
        close_account(self.owner, "ClosingPass123")
        for event in Event.objects.filter(notification__recipient=self.owner):
            self.assertEqual(event.facts, {}, event.kind)
