from django.db import connection
from django.utils import timezone

from apps.accounts.access import has_grant
from apps.accounts.models import StaffAccess, User
from apps.rentals.models import Booking
from apps.support.models import Conversation, SupportPreference
from apps.support.services import eligible_support_deliveries

from .booking_receipts import receipt_revisions
from .grouping import grouped_events
from .kinds import BOOKING_RECEIPTS, STAFF_DIGEST, UNIT_EVENTS
from .models import Delivery, Reminder
from .reminders import reminder_is_useful
from .work import still_waits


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
    elif event.kind in UNIT_EVENTS:
        Booking.objects.select_for_update().filter(pk=event.resource_ref).first()
    elif event.kind.startswith("staff."):
        # Also makes a withdrawn grant wait for, or win over, the mail that needs it.
        StaffAccess.objects.select_for_update().filter(user=recipient_id).first()
    elif event.kind.startswith("reminder."):
        reminder = Reminder.objects.filter(event=event).first()
        if reminder:
            Booking.objects.select_for_update().get(pk=reminder.booking_id)


def stopped(owner_id, choice):
    """Has the person stopped this kind of mail? No saved choice means it is on."""
    return SupportPreference.objects.filter(owner_id=owner_id, **{choice: False}).exists()


def digest_item_waits(delivery):
    """An unread notice whose work still waits and whose reader may still do it."""
    notice = delivery.notification
    return (
        notice.read_at is None
        and has_grant(notice.recipient, notice.event.grant)
        and still_waits(notice.event)
    )


def staff_mail_is_current(delivery):
    notice = delivery.notification
    if notice.event.kind not in STAFF_DIGEST:
        return not notice.event.grant or has_grant(notice.recipient, notice.event.grant)
    if stopped(notice.recipient_id, "staff_digest_email"):
        return False
    if not delivery.payload_digest:
        return digest_item_waits(delivery)
    # A retry repeats the first digest whole, so every grant in it must still hold.
    grants = {event.grant for event in grouped_events(delivery)}
    return all(has_grant(notice.recipient, grant) for grant in grants)


def eligible(delivery, *, now=None):
    now = now or timezone.now()
    owner = User.objects.get(pk=delivery.notification.recipient_id)
    event = delivery.notification.event
    if event.kind == "security.account_closed":
        from .security import closure_notice_waits

        return closure_notice_waits(event.resource_ref, owner)
    if owner.closed_at or owner.is_banned:
        return False
    if event.kind.startswith("security."):
        from .security import security_is_current

        return security_is_current(event.resource_ref, owner, now)
    if not owner.is_active or not owner.email:
        return False
    if event.kind.startswith("staff."):
        return staff_mail_is_current(delivery)
    if event.kind in BOOKING_RECEIPTS:
        return receipt_revisions(delivery).exists()
    if event.kind.startswith("reminder."):
        if event.kind == "reminder.pickup" and stopped(owner.pk, "pickup_reminder_email"):
            return False
        reminder = Reminder.objects.filter(event=event).first()
        return reminder is not None and reminder_is_useful(reminder, now)
    if event.kind == "support.reply":
        candidates = Delivery.objects.filter(pk=delivery.pk) | Delivery.objects.filter(
            grouped_into=delivery
        )
        return eligible_support_deliveries(candidates, now=now).exists()
    return True
