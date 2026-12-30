from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

from django.core.cache import cache
from django.test import TestCase, override_settings

from apps.rentals.booking import confirm_booking
from apps.rentals.booking_fixtures import (
    customer_fixture,
    fund_wallet,
    next_rental_day,
    set_booking_gate,
)
from apps.rentals.calendar import RentalCalendar
from apps.rentals.changes import commit_change, preview_change
from apps.rentals.models import Allocation, Unit
from apps.rentals.operations import prepare_booking
from apps.rentals.pickup import handover_booking, issue_pickup_code
from apps.rentals.quotes import create_phone_quote
from apps.rentals.returns import receive_unit
from apps.rentals.test_capacity import make_model
from apps.wallet.settlement_fixtures import inspected_booking
from apps.wallet.settlements import dispute_settlement, publish_settlement
from apps.wallet.test_fixtures import account

from .dispatch import dispatch_delivery
from .models import Delivery, Notification, Reminder
from .reminders import emit_due_reminders, reminder_is_useful, sync_booking_reminders


@override_settings(DEMO_MODE=True)
class ReminderTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = customer_fixture("reminder-owner")
        self.owner.first_name, self.owner.last_name = "Rental", "Customer"
        self.owner.save()
        self.ops = account("reminder-ops", "operations")
        self.finance = account("reminder-finance", "finance")
        self.manager = account("reminder-manager", "settings.manage")
        self.version = set_booking_gate(self.manager, True)
        self.calendar = RentalCalendar.from_configuration(self.version.configuration)
        self.model = make_model("reminder-camera")
        self.units = [
            Unit.objects.create(model=self.model, asset_no=f"reminder-{i}") for i in range(2)
        ]
        fund_wallet(self.owner, self.finance, 100000)

    def book(self, *, long=False, quantity=1, start=None):
        start = start or next_rental_day()
        end = next_rental_day(6) if long else start
        quote = create_phone_quote(
            self.ops,
            self.owner.pk,
            start,
            end,
            [{"model": self.model.slug, "quantity": quantity}],
            {"kind": "personal"},
        )
        return confirm_booking(self.owner, quote.public_id, quote.revision, uuid4().hex)[0]

    def handover(self, revision):
        segments = revision.lines.get().pricesegment_set.order_by("slot_id")
        with patch("apps.rentals.pickup.timezone.now", return_value=revision.pickup_at):
            booking = prepare_booking(
                self.ops,
                revision.booking_id,
                revision.sequence,
                {
                    segment.slot_id: {
                        "unit_id": unit.pk,
                        "condition": "Good",
                        "accessories": ["Case"],
                    }
                    for segment, unit in zip(segments, self.units, strict=False)
                },
            )
            credential = issue_pickup_code(
                self.owner, booking.pk, revision.sequence, booking.prepared_at, True
            )
            handover_booking(
                self.ops,
                booking.pk,
                revision.sequence,
                credential["code"],
                revision.agreement["contact"]["name"],
                False,
            )

    def test_confirmation_saves_future_pickup_once_and_no_site_notice_before_due(self):
        revision = self.book()
        reminder = Reminder.objects.get(booking_id=revision.booking_id)
        self.assertEqual(reminder.due_at, revision.pickup_at - timedelta(hours=24))
        self.assertEqual(reminder.expires_at, revision.pickup_at)
        sync_booking_reminders(revision.booking_id)
        self.assertEqual(Reminder.objects.count(), 1)
        self.assertEqual(Notification.objects.filter(recipient=self.owner).count(), 1)
        with patch("apps.notifications.reminders.timezone.now", return_value=reminder.due_at):
            emit_due_reminders()
            emit_due_reminders()
        self.assertEqual(Notification.objects.filter(recipient=self.owner).count(), 2)
        self.assertEqual(
            Delivery.objects.filter(notification__event__kind="reminder.pickup").count(), 1
        )

    def test_short_confirmation_does_not_create_backdated_reminders(self):
        day = next_rental_day()
        instant = self.calendar.instant(day, self.calendar.pickup_start) - timedelta(hours=1)
        with patch("apps.rentals.booking.timezone.now", return_value=instant):
            revision = self.book(start=day)
        self.assertFalse(Reminder.objects.filter(booking_id=revision.booking_id).exists())

    def test_handover_has_only_future_stages_and_due_boundary_suppresses(self):
        revision = self.book()
        self.handover(revision)
        self.assertIsNotNone(Reminder.objects.get(kind="pickup").cancelled_at)
        reminders = Reminder.objects.filter(kind__startswith="return")
        self.assertEqual(list(reminders.values_list("kind", flat=True)), ["return_2"])
        self.assertFalse(reminder_is_useful(reminders.get(), revision.due_at))
        with patch("apps.notifications.reminders.timezone.now", return_value=revision.due_at):
            emit_due_reminders()
        self.assertFalse(
            Notification.objects.filter(event__kind__startswith="reminder.return").exists()
        )

    def test_delayed_two_stage_recovery_keeps_only_latest_stage(self):
        revision = self.book(long=True)
        self.handover(revision)
        with patch(
            "apps.notifications.reminders.timezone.now",
            return_value=revision.due_at - timedelta(hours=1),
        ):
            emit_due_reminders()
        self.assertFalse(Notification.objects.filter(event__kind="reminder.return_24").exists())
        self.assertEqual(Notification.objects.filter(event__kind="reminder.return_2").count(), 1)

    def test_partial_return_keeps_other_unit_and_last_return_cancels(self):
        revision = self.book(long=True, quantity=2)
        self.handover(revision)
        allocations = list(
            Allocation.objects.filter(demand__booking_id=revision.booking_id).order_by("pk")
        )
        with patch(
            "apps.rentals.returns.timezone.now",
            return_value=revision.pickup_at + timedelta(hours=1),
        ):
            receive_unit(self.ops, revision.booking_id, allocations[0].pk)
            reminder = Reminder.objects.get(kind="return_24")
            self.assertTrue(reminder_is_useful(reminder, reminder.due_at))
            receive_unit(self.ops, revision.booking_id, allocations[1].pk)
        self.assertFalse(Reminder.objects.filter(cancelled_at__isnull=True).exists())

    def test_amendment_and_extension_replace_only_current_revision_schedule(self):
        revision = self.book()
        old = Reminder.objects.get(kind="pickup")
        end = self.calendar.next_workday(next_rental_day())
        preview = preview_change(
            self.owner, revision.booking_id, 1, "amend", {"end_date": end.isoformat()}
        )
        result, _ = commit_change(self.owner, revision.booking_id, preview.pk, uuid4().hex)
        old.refresh_from_db()
        self.assertIsNotNone(old.cancelled_at)
        self.handover(result)
        old_return = list(Reminder.objects.filter(revision=result, kind__startswith="return"))
        new_end = self.calendar.next_workday(end)
        with patch(
            "apps.rentals.changes.timezone.now", return_value=result.pickup_at + timedelta(hours=1)
        ):
            preview = preview_change(
                self.owner,
                revision.booking_id,
                result.sequence,
                "extend",
                {"end_date": new_end.isoformat()},
            )
            extended, _ = commit_change(self.owner, revision.booking_id, preview.pk, uuid4().hex)
        for reminder in old_return:
            reminder.refresh_from_db()
            self.assertIsNotNone(reminder.cancelled_at)
        self.assertTrue(
            Reminder.objects.filter(
                revision=extended, kind__startswith="return", cancelled_at__isnull=True
            ).exists()
        )

    def test_pickup_suppresses_at_window_start_even_if_delivery_was_queued(self):
        revision = self.book()
        reminder = Reminder.objects.get(kind="pickup")
        with patch("apps.notifications.reminders.timezone.now", return_value=reminder.due_at):
            emit_due_reminders()
        delivery = Delivery.objects.get(
            notification__event=Reminder.objects.get(pk=reminder.pk).event
        )
        with patch("apps.notifications.dispatch.timezone.now", return_value=revision.pickup_at):
            dispatch_delivery(delivery.pk)
        delivery.refresh_from_db()
        self.assertEqual(delivery.state, "suppressed")
        self.assertEqual(delivery.attempts, 0)

    def test_late_outcome_is_immediate_once_without_periodic_repeated_mail_or_money(self):
        from apps.notifications.models import Event
        from apps.rentals.tasks import scan_operational_issues
        from apps.wallet.models import LedgerEntry

        revision = self.book()
        self.handover(revision)
        count = LedgerEntry.objects.count()
        with patch(
            "apps.rentals.tasks.timezone.now", return_value=revision.due_at + timedelta(seconds=1)
        ):
            scan_operational_issues()
            scan_operational_issues()
        self.assertEqual(Event.objects.filter(kind="booking.late").count(), 1)
        self.assertEqual(
            Delivery.objects.filter(notification__event__kind="booking.late").count(), 1
        )
        self.assertEqual(LedgerEntry.objects.count(), count)

    def test_s2_cancels_s1_and_dispute_cancels_current_reminder_without_deadline_changes(self):
        revision, allocation, _ = inspected_booking(self.owner, self.ops, self.model, self.units[0])
        values = dict(
            booking_id=revision.booking_id,
            allocation_id=allocation.pk,
            expected_revision=0,
            reason="Synthetic repair",
            lines=[{"kind": "damaged", "amount_minor": 30, "rationale": "Repair"}],
        )
        first = publish_settlement(self.finance, uuid4().hex, **values)
        reminder = Reminder.objects.get(settlement_revision=first)
        self.assertEqual(reminder.due_at.astimezone(self.calendar.zone).hour, 9)
        second = publish_settlement(self.finance, uuid4().hex, **{**values, "expected_revision": 1})
        reminder.refresh_from_db()
        self.assertIsNotNone(reminder.cancelled_at)
        deadline = second.deadline_exclusive_at
        line = second.lines.get()
        dispute_settlement(
            self.owner,
            uuid4().hex,
            second.case_id,
            expected_revision=2,
            reason="Review",
            lines=[{"line_id": line.pk, "amount_minor": 10}],
        )
        self.assertIsNotNone(Reminder.objects.get(settlement_revision=second).cancelled_at)
        second.refresh_from_db()
        self.assertEqual(second.deadline_exclusive_at, deadline)
