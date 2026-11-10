from django.utils import timezone

from .models import Delivery, Event, Notification


def record_result(kind, resource_ref, recipient_id):
    event = Event.objects.create(kind=kind, resource_ref=resource_ref)
    notification = Notification.objects.create(event=event, recipient_id=recipient_id)
    Delivery.objects.create(
        notification=notification,
        channel=Delivery.Channel.EMAIL,
        due_at=timezone.now(),
    )
