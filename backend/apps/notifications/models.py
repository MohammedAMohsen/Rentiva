from django.conf import settings
from django.db import models


class Event(models.Model):
    kind = models.CharField(max_length=40)
    resource_ref = models.UUIDField()
    occurrence_ref = models.UUIDField(null=True, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "resource_ref"],
                condition=models.Q(occurrence_ref__isnull=True),
                name="unique_resource_event",
            ),
        ]


class Notification(models.Model):
    event = models.ForeignKey(Event, on_delete=models.PROTECT)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    read_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["event", "recipient"], name="unique_recipient_event"),
        ]
        indexes = [
            models.Index(
                fields=["recipient", "-created_at", "-id"], name="notice_recipient_created_idx"
            ),
        ]


class Delivery(models.Model):
    class Channel(models.TextChoices):
        EMAIL = "email"

    class State(models.TextChoices):
        PENDING = "pending"

    notification = models.ForeignKey(Notification, on_delete=models.PROTECT)
    channel = models.CharField(max_length=16, choices=Channel)
    state = models.CharField(max_length=16, choices=State, default=State.PENDING)
    due_at = models.DateTimeField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["notification", "channel"], name="unique_notice_channel"
            ),
        ]
        indexes = [
            models.Index(fields=["state", "due_at", "id"], name="delivery_due_idx"),
        ]
