"""Join the mail that belongs together into the first message that becomes due.

The caller holds the lock of the group's owner: the conversation, the booking,
or the employee's access row (see eligibility.lock_context).
"""

from apps.support.services import eligible_support_deliveries

from .kinds import STAFF_DIGEST, UNIT_EVENTS
from .models import Delivery, Event

WAITING = ("pending", "queued")


def release_group(delivery):
    """Give each joined staff item back its own turn, to be judged again on its own."""
    return Delivery.objects.filter(grouped_into=delivery, state="grouped").update(
        state="pending", grouped_into=None
    )


def join(identifiers, delivery):
    Delivery.objects.filter(pk__in=identifiers, state__in=WAITING).update(
        state="grouped", grouped_into=delivery, lease_until=None, queue_token=None
    )


def group_support_replies(delivery, now):
    event = delivery.notification.event
    if event.kind != "support.reply":
        return
    candidates = Delivery.objects.filter(
        notification__recipient_id=delivery.notification.recipient_id,
        notification__event__kind="support.reply",
        notification__event__resource_ref=event.resource_ref,
        switched_on=delivery.switched_on,
        state__in=WAITING,
        due_at__lte=now,
    ).exclude(pk=delivery.pk)
    # One set-based update keeps grouping bounded in query count as the thread grows.
    join(eligible_support_deliveries(candidates, now=now).values("pk"), delivery)


def group_events(delivery, now):
    """Fix the content of a grouped message before its first attempt.

    A retry must send the same bytes, so nothing joins once a digest is saved.
    """
    kind = delivery.notification.event.kind
    if delivery.payload_digest:
        return
    waiting = Delivery.objects.filter(
        notification__recipient_id=delivery.notification.recipient_id,
        switched_on=delivery.switched_on,
        state__in=WAITING,
        # A message that was already tried keeps its own group and its own retries.
        payload_digest="",
    ).exclude(pk=delivery.pk)
    if kind in UNIT_EVENTS:
        # Everything recorded for the booking so far is part of the same visit.
        same = waiting.filter(
            notification__event__kind__in=UNIT_EVENTS,
            notification__event__resource_ref=delivery.notification.event.resource_ref,
        )
        join(list(same.values_list("pk", flat=True)), delivery)
    elif kind in STAFF_DIGEST:
        from .eligibility import current_grants, digest_item_waits

        rows = waiting.filter(
            notification__event__kind__in=STAFF_DIGEST, due_at__lte=now
        ).select_related("notification__event")
        grants = current_grants(delivery.notification.recipient_id)
        # What is finished or read stays out, and is suppressed on its own turn.
        join([row.pk for row in rows if digest_item_waits(row, grants)], delivery)


def grouped_events(delivery):
    """The delivery's own event and those that joined it, oldest first."""
    joined = Event.objects.filter(notification__delivery__grouped_into=delivery)
    own = Event.objects.filter(pk=delivery.notification.event_id)
    return list((own | joined).distinct().order_by("created_at", "pk"))
