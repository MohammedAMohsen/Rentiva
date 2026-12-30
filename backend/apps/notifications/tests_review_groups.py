"""Failures the independent review found in slice 7b, each kept as a test."""

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from random import Random
from threading import Barrier
from time import monotonic
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from django.core import mail
from django.db import close_old_connections, connection
from django.db.backends.postgresql.psycopg_any import DateTimeTZRange
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.utils import timezone

from apps.accounts.models import AuditEvent, StaffAccess
from apps.accounts.staff_services import set_staff_grants
from apps.catalog.services import save_package, set_package_status
from apps.rentals.availability import SearchBudget, SearchExhausted, assignments_fit
from apps.rentals.booking import BookingConflict, confirm_booking
from apps.rentals.booking_fixtures import next_rental_day
from apps.rentals.models import Booking, CapacityDemand, Unit
from apps.rentals.operations import prepare_booking
from apps.rentals.quotes import create_phone_quote
from apps.rentals.returns import receive_unit
from apps.rentals.threats import model_shortage, read_inventory
from apps.support.services import (
    assign_conversation,
    change_state,
    create_conversation,
    send_message,
)
from apps.wallet.balance_check import check_wallets
from apps.wallet.models import Wallet, WalletAlert
from apps.wallet.test_fixtures import account

from .channels import ChannelResult
from .dispatch import dispatch_delivery, scan_deliveries
from .message_fixtures import MessageCase, fund_wallet, minutes
from .models import Delivery, Event, Notification
from .review import resend_delivery
from .staff import notify_staff, scan_threatened_bookings

MONEY = {"currency": "USD", "exponent": 2}


class GroupReviewCase(MessageCase):
    def attempt(self, delivery, moment, outcome=None):
        with (
            patch("apps.notifications.dispatch.timezone.now", return_value=moment),
            patch("apps.notifications.eligibility.timezone.now", return_value=moment),
        ):
            if outcome is None:
                dispatch_delivery(delivery.pk)
            else:
                with patch(
                    "apps.notifications.dispatch.send_message",
                    return_value=ChannelResult(outcome),
                ):
                    dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()

    def item(self, amount, grant="finance", kind="staff.topup_waiting"):
        resource = uuid4()
        notify_staff(kind, resource, grant, facts={**MONEY, "amount_minor": amount})
        return Delivery.objects.get(
            notification__event__resource_ref=resource, notification__recipient=self.finance
        )

    def mailed(self):
        return "\n".join(message.body for message in mail.outbox)


@patch("apps.notifications.work.CHECKS", {})
class DigestReviewTests(GroupReviewCase):
    def setUp(self):
        super().setUp()
        self.reviewer = account("mail-reviewer", "notifications.review")

    def test_a_retrying_digest_is_not_swallowed_by_the_next_one(self):
        first, second = self.item(1100), self.item(2200)
        due = first.due_at
        self.attempt(first, due, "temporary")
        second.refresh_from_db()
        self.assertEqual(second.grouped_into, first)
        third = self.item(3300)
        Delivery.objects.filter(pk=third.pk).update(due_at=due + minutes(30))
        self.attempt(third, due + minutes(30))
        self.attempt(first, due + minutes(31))
        self.assertEqual(len(mail.outbox), 2)
        for amount in ("11.00", "22.00", "33.00"):
            self.assertEqual(self.mailed().count(f"{amount} USD"), 1)

    def test_resending_after_a_withdrawal_leaves_out_what_the_reader_lost(self):
        StaffAccess.objects.filter(user=self.finance).update(grants=["finance", "operations"])
        lead = self.item(1100, "finance")
        kept = self.item(2200, "operations", "staff.refund_waiting")
        self.attempt(lead, lead.due_at, "permanent")
        set_staff_grants(self.manager, self.finance.pk, ["operations"])
        mail.outbox.clear()
        again = resend_delivery(self.reviewer, lead.pk, "The server was repaired")
        # The finance item leaves, and the operations item leads the new digest.
        self.assertEqual(again.pk, kept.pk)
        self.attempt(again, timezone.now() + minutes(60))
        self.assertEqual(again.state, "accepted")
        self.assertIn("22.00", self.mailed())
        self.assertNotIn("11.00", self.mailed())
        lead.refresh_from_db()
        self.assertEqual(lead.state, "suppressed")
        audit = AuditEvent.objects.get(action="notification.resent")
        self.assertEqual(audit.object_ref, str(lead.logical_key))

    def test_a_grant_withdrawn_between_retries_keeps_the_other_work(self):
        StaffAccess.objects.filter(user=self.finance).update(grants=["finance", "operations"])
        lead = self.item(1100)
        other = self.item(2200, "operations", "staff.refund_waiting")
        self.attempt(lead, lead.due_at, "temporary")
        StaffAccess.objects.filter(user=self.finance).update(grants=["operations"])
        self.attempt(lead, lead.due_at + minutes(60))
        self.attempt(other, lead.due_at + minutes(61))
        self.assertEqual((lead.state, other.state), ("suppressed", "accepted"))
        self.assertIn("22.00", self.mailed())
        self.assertNotIn("11.00", self.mailed())

    def test_a_digest_whose_lead_is_read_can_still_be_resent(self):
        lead, other = self.item(1100), self.item(2200)
        self.attempt(lead, lead.due_at, "permanent")
        Notification.objects.filter(pk=lead.notification_id).update(read_at=timezone.now())
        self.assertEqual(resend_delivery(self.reviewer, lead.pk, "Repaired").pk, other.pk)

    def test_a_broken_alert_does_not_stop_the_mail(self):
        with (
            patch("apps.notifications.staff.scan_failed_mail", side_effect=RuntimeError),
            patch("apps.notifications.dispatch.publish_delivery") as publish,
            self.assertLogs("apps.notifications", "ERROR"),
        ):
            delivery = self.item(1100)
            Delivery.objects.filter(pk=delivery.pk).update(due_at=timezone.now())
            scan_deliveries()
        publish.assert_called_once()


class UnitGroupReviewTests(GroupReviewCase):
    def test_a_retrying_unit_group_and_a_later_return_lose_nothing(self):
        self.units.append(Unit.objects.create(model=self.model, asset_no="mail-third"))
        self.addCleanup(self.units.pop)
        revision = self.book(quantity=3, funds=9000)
        allocations = self.hand_over(revision)
        returned = Delivery.objects.filter(
            notification__event__kind="booking.unit_returned"
        ).order_by("pk")
        with patch("apps.rentals.returns.timezone.now", return_value=revision.due_at):
            for allocation in allocations[:2]:
                receive_unit(self.ops, revision.booking_id, allocation.pk)
            first = returned.first()
            self.attempt(first, first.due_at, "temporary")
            receive_unit(self.ops, revision.booking_id, allocations[2].pk)
        self.attempt(returned.last(), first.due_at + minutes(30))
        self.attempt(first, first.due_at + minutes(31))
        self.assertEqual(self.mailed().count("وقت الاستلام"), 3)


class WalletReviewTests(GroupReviewCase):
    def test_an_employee_never_gets_a_difference_in_their_own_wallet(self):
        colleague = account("mail-colleague", "finance")
        own = fund_wallet(self.finance, colleague, 5000)
        other = fund_wallet(self.owner, colleague, 5000)
        Wallet.objects.update(available_minor=5100)
        with self.assertLogs("apps.wallet", "ERROR"):
            check_wallets()

        def wallets(person):
            notice = Notification.objects.get(
                event__kind="staff.wallet_difference", recipient=person
            )
            return {row["wallet"] for row in notice.event.facts["wallets"]}

        self.assertEqual(wallets(self.finance), {other.pk})
        self.assertEqual(wallets(colleague), {own.pk, other.pk})

    def test_a_difference_nobody_else_can_see_waits_for_a_colleague(self):
        fund_wallet(self.finance, self.manager, 5000)
        Wallet.objects.update(available_minor=5100)
        for expected in (0, 1):
            with self.assertLogs("apps.wallet", "ERROR"):
                check_wallets()
            alerted = WalletAlert.objects.filter(notified_at__isnull=False).count()
            self.assertEqual(alerted, expected)
            account(f"mail-new-{expected}", "finance")


class SupportReviewTests(GroupReviewCase):
    def setUp(self):
        super().setUp()
        self.first = account("mail-first", "support")
        self.second = account("mail-second", "support")
        self.assigner = account("mail-assigner", "support.assign")
        self.conversation = create_conversation(self.owner)

    def ask(self, key):
        send_message(self.owner, self.conversation.pk, key, "Question")

    def test_each_question_after_an_answer_is_a_new_notice(self):
        assign_conversation(self.assigner, self.conversation.pk, self.first.pk)
        self.ask("one")
        self.ask("one-more")
        send_message(self.first, self.conversation.pk, "answer", "Answer")
        self.ask("two")
        self.assertEqual(Notification.objects.filter(recipient=self.first).count(), 2)

    def test_a_reassigned_question_waits_for_the_new_agent_only(self):
        assign_conversation(self.assigner, self.conversation.pk, self.first.pk)
        self.ask("one")
        assign_conversation(self.assigner, self.conversation.pk, self.second.pk)
        old = Delivery.objects.get(notification__recipient=self.first)
        new = Delivery.objects.get(notification__recipient=self.second)
        self.attempt(old, old.due_at)
        self.attempt(new, new.due_at)
        self.assertEqual((old.state, new.state), ("suppressed", "accepted"))

    def test_a_reopened_question_is_a_new_notice(self):
        assign_conversation(self.assigner, self.conversation.pk, self.first.pk)
        self.ask("one")
        change_state(self.first, self.conversation.pk, "closed")
        change_state(self.owner, self.conversation.pk, "open")
        self.ask("two")
        self.assertEqual(Notification.objects.filter(recipient=self.first).count(), 2)

    def test_a_question_returns_to_the_assigner_when_the_agent_lost_the_grant(self):
        self.ask("one")
        assign_conversation(self.assigner, self.conversation.pk, self.first.pk)
        StaffAccess.objects.filter(user=self.first).update(grants=["finance"])
        self.ask("two")
        self.assertEqual(Notification.objects.filter(recipient=self.assigner).count(), 2)


class ThreatReviewTests(GroupReviewCase):
    def scan(self, revision, hours):
        moment = revision.pickup_at - timedelta(hours=hours)
        with patch("apps.notifications.staff.timezone.now", return_value=moment):
            scan_threatened_bookings()

    def alerts(self):
        return Event.objects.filter(kind="staff.booking_at_risk_urgent")

    def broken(self, *units):
        Unit.objects.filter(model=self.model).update(physical_state="ready")
        Unit.objects.filter(pk__in=[unit.pk for unit in units]).update(
            physical_state="maintenance"
        )

    def prepare(self, revision, unit):
        slot = revision.lines.get().pricesegment_set.get().slot_id
        with patch("apps.rentals.pickup.timezone.now", return_value=revision.pickup_at):
            prepare_booking(
                self.ops,
                revision.booking_id,
                1,
                {slot: {"unit_id": unit.pk, "accessories": [], "condition": "Good"}},
            )

    def test_a_booking_that_breaks_again_alerts_again(self):
        revision = self.book(offset=5)
        for hours, units in ((23, self.units), (20, ()), (6, self.units), (5, self.units)):
            self.broken(*units)
            self.scan(revision, hours)
        self.assertEqual(self.alerts().count(), 2)

    def test_a_spare_unit_in_maintenance_alarms_nobody(self):
        prepared = self.book(offset=5)
        self.prepare(prepared, self.units[0])
        self.broken(self.units[1])
        self.scan(prepared, 20)
        self.assertFalse(self.alerts().exists())
        self.assertFalse(Event.objects.filter(kind="staff.booking_at_risk").exists())

    def test_the_prepared_unit_breaking_alarms_only_its_booking(self):
        first, second = self.book(offset=5), self.book(offset=5)
        self.prepare(first, self.units[0])
        self.prepare(second, self.units[1])
        self.broken(self.units[0])
        self.scan(first, 20)
        self.assertEqual(self.alerts().get().resource_ref, first.booking_id)

    def test_two_unprepared_bookings_for_one_unit_are_both_at_risk(self):
        first, _ = self.book(offset=5), self.book(offset=5)
        self.broken(self.units[1])
        self.scan(first, 20)
        self.assertEqual(
            set(self.alerts().values_list("resource_ref", flat=True)),
            set(Booking.objects.values_list("pk", flat=True)),
        )

    def test_two_lines_of_one_booking_share_the_units(self):
        line = {"model": self.model, "quantity": 1, "essential": True}
        package = save_package(
            account("mail-catalog", "catalog.manage"),
            {
                "slug": "mail-package",
                "labels": {"en": "Package", "ar": "حزمة"},
                "components": [line],
            },
        )
        set_package_status(account("mail-editor", "catalog.manage"), package.pk, "published")
        fund_wallet(self.owner, self.finance, 5000)
        day = next_rental_day(5)
        lines = [
            {"model": self.model.slug, "quantity": 1},
            {"package": "mail-package", "quantity": 1},
        ]
        quote = create_phone_quote(self.ops, self.owner.pk, day, day, lines, {"kind": "personal"})
        revision, _ = confirm_booking(self.owner, quote.public_id, quote.revision, uuid4().hex)
        self.assertEqual(CapacityDemand.objects.count(), 2)
        self.broken(self.units[1])
        self.scan(revision, 20)
        self.assertEqual(self.alerts().count(), 1)

    def test_a_slow_check_does_not_repeat_the_alert(self):
        revision = self.book(quantity=2, offset=5)
        self.broken(self.units[1])
        Unit.objects.create(model=self.model, asset_no="mail-spare")
        for minute in range(6):
            slow = SearchExhausted if minute % 2 == 0 else None
            with patch(
                "apps.rentals.threats.read_inventory", side_effect=slow, wraps=read_inventory
            ):
                self.scan(revision, 20 - minute / 60)
        self.assertEqual(self.alerts().count(), 1)


class ShortageRuleTests(SimpleTestCase):
    """Random schedules: whenever they cannot all be served, somebody is named."""

    def period(self, start, days):
        origin = datetime(2027, 1, 1, tzinfo=UTC)
        first = origin + timedelta(days=start)
        return DateTimeTZRange(first, first + timedelta(days=days), "[)")

    def test_no_impossible_schedule_is_silent_and_no_possible_one_alarms(self):
        random = Random(7)
        impossible = 0
        for _ in range(3000):
            units = list(range(1, random.randint(2, 4)))
            blocked = defaultdict(list)
            for unit in units:
                for _ in range(random.randint(0, 2)):
                    blocked[unit].append(self.period(random.randint(0, 8), random.randint(1, 2)))
            demands = {
                key: (1, self.period(random.randint(0, 7), random.randint(1, 4)), 1)
                for key in range(1, random.randint(2, 6))
            }
            wanted = [(period, 1) for _, period, _ in demands.values()]
            possible = assignments_fit(
                wanted, defaultdict(list, blocked), units, SearchBudget(10000, monotonic() + 5)
            )
            named = False
            for key, (_, period, _) in demands.items():
                rivals = {other: row for other, row in demands.items() if other != key}
                shortage = model_shortage(
                    1,
                    [SimpleNamespace(pk=key, period=period, quantity=1)],
                    defaultdict(list),
                    (rivals, {1: units}, blocked, []),
                    SearchBudget(10000, monotonic() + 5),
                )
                named |= shortage.lacks or bool(shortage.crowd)
            impossible += not possible
            self.assertEqual(named, not possible, (units, dict(blocked), demands))
        self.assertGreater(impossible, 500)


@override_settings(DEMO_MODE=True, NOTIFICATION_FAKE_ROOT="")
class ResendRaceTests(TransactionTestCase):
    def test_a_reviewer_resending_their_own_digest_twice_does_not_deadlock(self):
        reviewer = account("race-reviewer", "finance", "notifications.review")
        for _ in range(8):
            notify_staff(
                "staff.topup_waiting", uuid4(), "finance", facts={**MONEY, "amount_minor": 100}
            )
            stopped = Delivery.objects.latest("pk")
            Delivery.objects.filter(pk=stopped.pk).update(state="needs_review")
            ready = Barrier(2, timeout=10)

            def resend(_, stopped=stopped, ready=ready):
                close_old_connections()
                try:
                    ready.wait()
                    resend_delivery(reviewer, stopped.pk, "Repaired")
                    return "sent"
                except BookingConflict as error:
                    return error.get_codes()["detail"]
                finally:
                    connection.close()

            with (
                patch("apps.notifications.work.CHECKS", {}),
                patch("apps.notifications.review.wake_after_commit"),
                ThreadPoolExecutor(max_workers=2) as pool,
            ):
                results = sorted(map(str, pool.map(resend, range(2))))
            self.assertEqual(results, ["delivery_not_stopped", "sent"])
