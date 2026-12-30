import uuid

from django.conf import settings
from django.db import models


class Event(models.Model):
    kind = models.CharField(max_length=40)
    resource_ref = models.UUIDField()
    occurrence_ref = models.UUIDField(null=True, unique=True)
    # What the document says, saved with the event: later balances never change it.
    facts = models.JSONField(default=dict)
    # A staff event is visible only while its reader holds this grant.
    grant = models.CharField(max_length=40, blank=True, default="", db_default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["kind", "resource_ref"],
                condition=models.Q(occurrence_ref__isnull=True),
                name="unique_resource_event",
            ),
        ]


class Receipt(models.Model):
    """The printed number of a money event. Numbers never repeat, and may skip."""

    event = models.OneToOneField(Event, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    @property
    def number(self):
        return f"RC-{self.created_at:%Y}-{self.pk:06d}"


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
                fields=["recipient"],
                condition=models.Q(read_at__isnull=True),
                name="notice_unread_recipient_idx",
            ),
            models.Index(
                fields=["recipient", "-created_at", "-id"], name="notice_recipient_created_idx"
            ),
        ]


class Delivery(models.Model):
    class Channel(models.TextChoices):
        EMAIL = "email"

    class State(models.TextChoices):
        PENDING = "pending"
        QUEUED = "queued"
        SENDING = "sending"
        ACCEPTED = "accepted"
        UNKNOWN = "unknown"
        NEEDS_REVIEW = "needs_review"
        SUPPRESSED = "suppressed"
        GROUPED = "grouped"

    notification = models.ForeignKey(Notification, on_delete=models.PROTECT)
    channel = models.CharField(max_length=16, choices=Channel)
    state = models.CharField(max_length=16, choices=State, default=State.PENDING)
    due_at = models.DateTimeField()
    logical_key = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    available_at = models.DateTimeField(null=True)
    queue_token = models.UUIDField(null=True, editable=False)
    lease_until = models.DateTimeField(null=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    payload_digest = models.CharField(max_length=64, blank=True, editable=False)
    language = models.CharField(max_length=2, blank=True, editable=False)
    outcome = models.CharField(max_length=40, blank=True)
    accepted_at = models.DateTimeField(null=True)
    reconciled_at = models.DateTimeField(null=True)
    grouped_into = models.ForeignKey("self", null=True, on_delete=models.PROTECT)
    # Saved with the event, so opening a switch later never mails old events.
    switched_on = models.BooleanField(default=False, db_default=False, editable=False)
    # Six tries, and six more each time a reviewer sends the message again.
    attempt_limit = models.PositiveSmallIntegerField(default=6, db_default=6, editable=False)
    review_alerted_at = models.DateTimeField(null=True, editable=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["notification", "channel"], name="unique_notice_channel"
            ),
            models.CheckConstraint(
                condition=models.Q(attempts__lte=models.F("attempt_limit")),
                name="delivery_attempt_cap",
            ),
        ]
        indexes = [
            models.Index(fields=["state", "due_at", "id"], name="delivery_due_idx"),
            models.Index(fields=["state", "lease_until"], name="delivery_lease_idx"),
        ]


class DeliveryAttempt(models.Model):
    class Outcome(models.TextChoices):
        STARTED = "started"
        ACCEPTED = "accepted"
        TEMPORARY = "temporary"
        PERMANENT = "permanent"
        UNKNOWN = "unknown"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    delivery = models.ForeignKey(Delivery, on_delete=models.PROTECT, related_name="history")
    number = models.PositiveSmallIntegerField()
    outcome = models.CharField(max_length=16, choices=Outcome, default=Outcome.STARTED)
    started_at = models.DateTimeField()
    lease_until = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True)
    provider_ref = models.CharField(max_length=128, blank=True)

    class Meta:
        ordering = ["number"]
        constraints = [
            models.UniqueConstraint(fields=["delivery", "number"], name="delivery_attempt_number"),
            models.UniqueConstraint(
                fields=["delivery"],
                condition=models.Q(outcome__in=["started", "unknown"]),
                name="delivery_one_unresolved_attempt",
            ),
            models.CheckConstraint(
                condition=models.Q(number__gte=1), name="delivery_attempt_range"
            ),
        ]


class Reminder(models.Model):
    class Kind(models.TextChoices):
        PICKUP = "pickup"
        RETURN_24 = "return_24"
        RETURN_2 = "return_2"
        OBJECTION = "objection"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.ForeignKey("rentals.Booking", on_delete=models.PROTECT)
    revision = models.ForeignKey("rentals.Revision", null=True, on_delete=models.PROTECT)
    settlement_revision = models.ForeignKey(
        "wallet.SettlementRevision", null=True, on_delete=models.PROTECT
    )
    kind = models.CharField(max_length=16, choices=Kind)
    due_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    cancelled_at = models.DateTimeField(null=True)
    event = models.OneToOneField(Event, null=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(revision__isnull=False, settlement_revision__isnull=True)
                    | models.Q(revision__isnull=True, settlement_revision__isnull=False)
                ),
                name="reminder_one_revision",
            ),
            models.UniqueConstraint(
                fields=["revision", "kind", "expires_at"], name="reminder_booking_stage"
            ),
            models.UniqueConstraint(
                fields=["settlement_revision", "kind"], name="reminder_settlement_stage"
            ),
        ]
        indexes = [models.Index(fields=["cancelled_at", "due_at"], name="reminder_due_idx")]


class BookingThreat(models.Model):
    """One spell in which a booking may not get its equipment. A new spell alerts again."""

    booking = models.ForeignKey("rentals.Booking", on_delete=models.PROTECT)
    started_at = models.DateTimeField()
    ended_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["booking"],
                condition=models.Q(ended_at__isnull=True),
                name="one_open_booking_threat",
            ),
        ]


class DeliveryReconciliation(models.Model):
    attempt = models.ForeignKey(DeliveryAttempt, on_delete=models.PROTECT, related_name="matches")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    source = models.CharField(max_length=12)
    outcome = models.CharField(max_length=16)
    reason = models.CharField(max_length=300, blank=True)
    evidence = models.CharField(max_length=128, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class SecurityMessage(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    kind = models.CharField(max_length=32)
    recipient = models.EmailField()
    new_email = models.EmailField(blank=True)
    state_digest = models.CharField(max_length=64)
    token_timestamp = models.PositiveBigIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
