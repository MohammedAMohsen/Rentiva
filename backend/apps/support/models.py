import uuid

from django.conf import settings
from django.db import models


class Conversation(models.Model):
    class State(models.TextChoices):
        OPEN = "open"
        WAITING = "waiting_customer"
        CLOSED = "closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    booking = models.ForeignKey("rentals.Booking", null=True, on_delete=models.PROTECT)
    topup = models.ForeignKey("wallet.TopUpRequest", null=True, on_delete=models.PROTECT)
    state = models.CharField(max_length=20, choices=State, default=State.OPEN)
    assigned_to = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="support_work"
    )
    visibility_version = models.PositiveIntegerField(default=1)
    next_seq = models.PositiveBigIntegerField(default=1)
    closed_at = models.DateTimeField(null=True)
    reviewed_at = models.DateTimeField(null=True)
    minimized_at = models.DateTimeField(null=True)
    preservation_hold = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(booking__isnull=True) | models.Q(topup__isnull=True),
                name="support_one_context",
            ),
        ]
        indexes = [
            models.Index(fields=["owner", "-updated_at", "id"]),
            models.Index(fields=["assigned_to", "-updated_at", "id"]),
        ]


class Assignment(models.Model):
    conversation = models.ForeignKey(Conversation, on_delete=models.PROTECT)
    agent = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    changed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="support_assignments"
    )
    began_at = models.DateTimeField(auto_now_add=True)
    ended_at = models.DateTimeField(null=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["conversation"],
                condition=models.Q(ended_at__isnull=True),
                name="support_current_assignment",
            ),
        ]


class Message(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(
        Conversation, on_delete=models.PROTECT, related_name="messages"
    )
    seq = models.PositiveBigIntegerField()
    sender = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    from_staff = models.BooleanField(default=False)
    internal = models.BooleanField(default=False)
    important = models.BooleanField(default=False)
    client_key = models.CharField(max_length=100)
    request_hash = models.CharField(max_length=64)
    body = models.TextField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["conversation", "seq"], name="support_message_seq"),
            models.UniqueConstraint(
                fields=["conversation", "sender", "client_key"], name="support_message_key"
            ),
        ]
        indexes = [models.Index(fields=["conversation", "internal", "seq"])]


class Attachment(models.Model):
    file = models.OneToOneField("files.FileObject", on_delete=models.PROTECT)
    message = models.ForeignKey(Message, on_delete=models.PROTECT, related_name="attachments")


class MessageReceipt(models.Model):
    message = models.ForeignKey(Message, on_delete=models.PROTECT, related_name="receipts")
    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    shown_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["message", "viewer"], name="support_receipt_viewer"),
        ]


class MessageCursor(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    conversation = models.ForeignKey(Conversation, on_delete=models.CASCADE)
    viewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    visibility_version = models.PositiveIntegerField()
    internal = models.BooleanField(default=False)
    boundary = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["conversation", "viewer", "visibility_version", "internal", "boundary"],
                name="support_cursor_position",
            ),
        ]


class SupportPreference(models.Model):
    """The mail a person may stop. No row means every kind is on."""

    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    email_enabled = models.BooleanField(default=True)
    pickup_reminder_email = models.BooleanField(default=True, db_default=True)
    staff_digest_email = models.BooleanField(default=True, db_default=True)
    updated_at = models.DateTimeField(auto_now=True)
