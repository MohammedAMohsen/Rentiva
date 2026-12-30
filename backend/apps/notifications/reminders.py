import logging
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from django.db import transaction
from django.utils import timezone

from apps.rentals.calendar import RentalCalendar
from apps.rentals.models import Allocation, Booking
from apps.wallet.models import Dispute, SettlementCase, SettlementDecision

from .models import Delivery, Event, Notification, Reminder

logger = logging.getLogger(__name__)


def sync_booking_reminders(booking_id):
    booking = Booking.objects.select_related("current_revision__operating_version").get(
        pk=booking_id
    )
    revision = booking.current_revision
    if not revision:
        return
    now = timezone.now()
    reminders = Reminder.objects.filter(
        booking=booking, revision__isnull=False, cancelled_at__isnull=True
    )
    reminders.exclude(revision=revision).update(cancelled_at=now)
    if booking.state in ("confirmed", "preparing"):
        reminders.exclude(kind="pickup").update(cancelled_at=now)
        if revision.pickup_at - timedelta(hours=24) > now:
            Reminder.objects.get_or_create(
                booking=booking,
                revision=revision,
                kind="pickup",
                expires_at=revision.pickup_at,
                defaults={"due_at": revision.pickup_at - timedelta(hours=24)},
            )
    elif booking.state in ("handed_over", "partial_return"):
        reminders.filter(kind="pickup").update(cancelled_at=now)
        dues = list(
            Allocation.objects.filter(
                demand__booking=booking, active=True, handed_over_at__isnull=False
            )
            .values_list("due_at", flat=True)
            .distinct()
        )
        reminders.exclude(expires_at__in=dues).update(cancelled_at=now)
        for due in dues:
            for kind, hours in (("return_24", 24), ("return_2", 2)):
                instant = due - timedelta(hours=hours)
                if instant > now:
                    Reminder.objects.get_or_create(
                        booking=booking,
                        revision=revision,
                        kind=kind,
                        expires_at=due,
                        defaults={"due_at": instant},
                    )
    else:
        reminders.update(cancelled_at=now)


def sync_settlement_reminders(case_id):
    case = SettlementCase.objects.select_related("current_revision").get(pk=case_id)
    revision = case.current_revision
    now = timezone.now()
    reminders = Reminder.objects.filter(settlement_revision__case=case, cancelled_at__isnull=True)
    reminders.exclude(settlement_revision=revision).update(cancelled_at=now)
    if not revision:
        return
    if (
        Dispute.objects.filter(revision=revision).exists()
        or SettlementDecision.objects.filter(revision=revision).exists()
    ):
        reminders.update(cancelled_at=now)
        return
    instant = datetime.combine(
        revision.deadline_local_date, time(9), ZoneInfo(revision.timezone)
    ).astimezone(UTC)
    if instant > now:
        Reminder.objects.get_or_create(
            booking=case.booking,
            settlement_revision=revision,
            kind="objection",
            defaults={"due_at": instant, "expires_at": revision.deadline_exclusive_at},
        )


def reminder_is_useful(reminder, now):
    if reminder.cancelled_at or reminder.expires_at <= now:
        return False
    if reminder.settlement_revision_id:
        revision = reminder.settlement_revision
        return (
            SettlementCase.objects.filter(pk=revision.case_id, current_revision=revision).exists()
            and not Dispute.objects.filter(revision=revision).exists()
            and not SettlementDecision.objects.filter(revision=revision).exists()
        )
    booking = Booking.objects.get(pk=reminder.booking_id)
    if booking.current_revision_id != reminder.revision_id:
        return False
    if reminder.kind == "pickup":
        return booking.state in ("confirmed", "preparing")
    if booking.state not in ("handed_over", "partial_return"):
        return False
    if not Allocation.objects.filter(
        demand__booking=booking,
        active=True,
        handed_over_at__isnull=False,
        due_at=reminder.expires_at,
    ).exists():
        return False
    # During recovery send only the latest still-useful return stage.
    return not (
        reminder.kind == "return_24"
        and Reminder.objects.filter(
            booking=booking,
            revision_id=reminder.revision_id,
            kind="return_2",
            expires_at=reminder.expires_at,
            cancelled_at__isnull=True,
            due_at__lte=now,
        ).exists()
    )


def reminder_schedule(reminder):
    if reminder.settlement_revision_id:
        revision = reminder.settlement_revision
        deadline = revision.deadline_exclusive_at.astimezone(ZoneInfo(revision.timezone))
        return (
            f"{revision.deadline_local_date.isoformat()} / "
            f"{deadline.isoformat()} ({revision.timezone})"
        )
    revision = reminder.revision
    calendar = RentalCalendar.from_configuration(revision.operating_version.configuration)
    if reminder.kind == "pickup":
        end = datetime.fromisoformat(revision.agreement["pickup_ends_at"])
        return (
            f"{revision.pickup_at.astimezone(calendar.zone).isoformat()} – "
            f"{end.astimezone(calendar.zone).isoformat()} ({calendar.zone.key})"
        )
    return f"{reminder.expires_at.astimezone(calendar.zone).isoformat()} ({calendar.zone.key})"


@transaction.atomic
def emit_reminder(identifier):
    reminder = Reminder.objects.select_related("booking").get(pk=identifier)
    # Domain writers already hold the booking lock before touching reminders.
    Booking.objects.select_for_update().get(pk=reminder.booking_id)
    reminder = Reminder.objects.select_for_update().get(pk=identifier)
    now = timezone.now()
    if reminder.event_id or reminder.due_at > now:
        return
    if not reminder_is_useful(reminder, now):
        reminder.cancelled_at = now
        reminder.save(update_fields=["cancelled_at"])
        return
    event = Event.objects.create(
        kind=f"reminder.{reminder.kind}",
        resource_ref=(
            reminder.settlement_revision.case_id
            if reminder.settlement_revision_id
            else reminder.booking_id
        ),
        occurrence_ref=reminder.pk,
    )
    notice = Notification.objects.create(event=event, recipient_id=reminder.booking.customer_id)
    Delivery.objects.create(notification=notice, channel="email", due_at=now)
    reminder.event = event
    reminder.save(update_fields=["event"])


def due_reminders():
    return list(
        Reminder.objects.filter(
            due_at__lte=timezone.now(),
            cancelled_at__isnull=True,
            event__isnull=True,
        )
        .order_by("due_at", "pk")
        .values_list("pk", flat=True)[:100]
    )


def emit_due_reminders():
    for identifier in due_reminders():
        try:
            emit_reminder(identifier)
        except Exception:
            # The scanner also carries account and booking mail, which must not wait.
            logger.exception("Reminder %s was not issued.", identifier)
