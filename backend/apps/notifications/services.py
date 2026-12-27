from django.db import transaction
from django.utils import timezone

from .models import Delivery, Event, Notification, enabled_receipt_kinds


@transaction.atomic
def record_result(kind, resource_ref, recipient_id, *, occurrence_ref=None):
    event = Event.objects.create(
        kind=kind, resource_ref=resource_ref, occurrence_ref=occurrence_ref
    )
    notification = Notification.objects.create(event=event, recipient_id=recipient_id)
    delivery = Delivery.objects.create(
        notification=notification,
        channel=Delivery.Channel.EMAIL,
        due_at=timezone.now(),
        booking_receipt=kind in enabled_receipt_kinds(),
    )
    if kind.startswith("booking."):
        from .reminders import sync_booking_reminders

        sync_booking_reminders(resource_ref)
    elif kind.startswith("settlement."):
        from .reminders import sync_settlement_reminders

        sync_settlement_reminders(resource_ref)
    from .dispatch import wake_delivery

    transaction.on_commit(lambda: wake_delivery(delivery.pk))
    return notification
