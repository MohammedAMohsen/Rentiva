from django.db import connection
from django.utils import timezone

from apps.accounts.models import User
from apps.rentals.models import Booking
from apps.support.models import Conversation
from apps.support.services import eligible_support_deliveries

from .booking_receipts import receipt_revisions
from .models import Delivery, Reminder
from .reminders import reminder_is_useful


def lock_context(delivery):
    recipient_id = delivery.notification.recipient_id
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM accounts_user WHERE id = %s FOR SHARE", [recipient_id])
        cursor.execute(
            "SELECT id FROM accounts_profile WHERE user_id = %s FOR SHARE", [recipient_id]
        )
    event = delivery.notification.event
    if event.kind == "support.reply":
        Conversation.objects.select_for_update().filter(pk=event.resource_ref).first()
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT id FROM support_supportpreference WHERE owner_id = %s FOR SHARE",
                [recipient_id],
            )
    elif event.kind.startswith("reminder."):
        reminder = Reminder.objects.filter(event=event).first()
        if reminder:
            Booking.objects.select_for_update().get(pk=reminder.booking_id)


def eligible(delivery, *, now=None):
    now = now or timezone.now()
    owner = User.objects.get(pk=delivery.notification.recipient_id)
    if owner.closed_at or owner.is_banned:
        return False
    event = delivery.notification.event
    if event.kind.startswith("security."):
        from .security import security_is_current

        return security_is_current(event.resource_ref, owner, now)
    if not owner.is_active:
        return False
    if delivery.is_booking_receipt:
        return bool(owner.email) and receipt_revisions(delivery).exists()
    if event.kind.startswith("reminder."):
        reminder = Reminder.objects.filter(event=event).first()
        return reminder is not None and reminder_is_useful(reminder, now)
    if event.kind == "support.reply":
        candidates = Delivery.objects.filter(pk=delivery.pk) | Delivery.objects.filter(
            grouped_into=delivery
        )
        return eligible_support_deliveries(candidates, now=now).exists()
    return True


def group_support_replies(delivery, now):
    event = delivery.notification.event
    if event.kind != "support.reply":
        return
    candidates = (
        Delivery.objects.filter(
            notification__recipient_id=delivery.notification.recipient_id,
            notification__event__kind="support.reply",
            notification__event__resource_ref=event.resource_ref,
            state__in=["pending", "queued"],
            due_at__lte=now,
        )
        .exclude(pk=delivery.pk)
        .select_related("notification__event")
        .order_by("pk")
    )
    # One set-based update keeps grouping bounded in query count as the thread grows.
    identifiers = eligible_support_deliveries(candidates, now=now).values("pk")
    Delivery.objects.filter(pk__in=identifiers, state__in=["pending", "queued"]).update(
        state="grouped",
        grouped_into=delivery,
        lease_until=None,
        queue_token=None,
    )
