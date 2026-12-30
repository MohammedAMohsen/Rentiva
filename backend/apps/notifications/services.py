from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from .facts import collect_facts
from .kinds import (
    BELL_ONLY,
    RECEIPT_KINDS,
    STAFF_DIGEST,
    UNIT_EVENTS,
    mail_switched_on,
)
from .models import Delivery, Event, Notification, Receipt

UNIT_GROUP_DELAY = timedelta(minutes=10)
DIGEST_MINUTES = 30


def mail_due_at(kind, now):
    """Mail that is grouped waits for the rest of its group."""
    if kind in UNIT_EVENTS:
        return now + UNIT_GROUP_DELAY
    if kind in STAFF_DIGEST:
        start = now.replace(minute=0, second=0, microsecond=0)
        passed = (now - start) // timedelta(minutes=DIGEST_MINUTES)
        return start + timedelta(minutes=DIGEST_MINUTES * (passed + 1))
    return now


def create_delivery(notification, *, due_at, language=""):
    return Delivery.objects.create(
        notification=notification,
        channel=Delivery.Channel.EMAIL,
        due_at=due_at,
        language=language,
        switched_on=mail_switched_on(notification.event.kind),
    )


def wake_after_commit(delivery):
    from .dispatch import wake_delivery

    transaction.on_commit(lambda: wake_delivery(delivery.pk))


def announce(event, recipient_ids, *, wake=True):
    """Put one event in each bell, and save the intent to mail it."""
    now = timezone.now()
    due_at = mail_due_at(event.kind, now)
    notices = []
    for recipient_id in recipient_ids:
        notice = Notification.objects.create(event=event, recipient_id=recipient_id)
        notices.append(notice)
        if event.kind in BELL_ONLY:
            continue
        delivery = create_delivery(notice, due_at=due_at)
        # The scanner sends what is due later.
        if wake and due_at <= now:
            wake_after_commit(delivery)
    return notices


@transaction.atomic
def record_result(kind, resource_ref, recipient_id, *, occurrence_ref=None, facts=None):
    if facts is None:
        facts = collect_facts(kind, resource_ref, occurrence_ref)
    event = Event.objects.create(
        kind=kind, resource_ref=resource_ref, occurrence_ref=occurrence_ref, facts=facts
    )
    if kind in RECEIPT_KINDS:
        Receipt.objects.create(event=event)
    (notification,) = announce(event, [recipient_id])
    if kind.startswith("booking."):
        from .reminders import sync_booking_reminders

        sync_booking_reminders(resource_ref)
    elif kind.startswith("settlement."):
        from .reminders import sync_settlement_reminders

        sync_settlement_reminders(resource_ref)
    from .staff import follow_customer_event

    follow_customer_event(event, recipient_id)
    return notification
