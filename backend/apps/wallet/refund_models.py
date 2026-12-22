import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q


class FundingPayee(models.Model):
    source = models.OneToOneField("wallet.FundingSource", on_delete=models.PROTECT)
    payer_reference = models.CharField(max_length=120)
    original_account = models.CharField(max_length=120)
    verification_reference = models.CharField(max_length=120)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    verified_at = models.DateTimeField(auto_now_add=True)


class RefundDestination(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    payee = models.ForeignKey(FundingPayee, on_delete=models.PROTECT, related_name="destinations")
    version = models.PositiveIntegerField()
    available = models.BooleanField(default=True)
    account = models.CharField(max_length=120)
    verification_reference = models.CharField(max_length=120)
    reason = models.CharField(max_length=500)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-version"]
        constraints = [
            models.UniqueConstraint(fields=["payee", "version"], name="refund_destination_version"),
            models.CheckConstraint(condition=Q(version__gt=0), name="refund_destination_positive"),
        ]


class RefundPreview(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    wallet = models.ForeignKey("wallet.Wallet", on_delete=models.PROTECT)
    refund = models.ForeignKey(
        "RefundRequest", null=True, on_delete=models.PROTECT, related_name="+"
    )
    amount_minor = models.PositiveBigIntegerField()
    parts = models.JSONField()
    expires_at = models.DateTimeField()
    consumed_at = models.DateTimeField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)


class RefundRequest(models.Model):
    class State(models.TextChoices):
        REQUESTED = "requested"
        NEEDS_CONSENT = "needs_consent"
        PROCESSING = "processing"
        SENT = "sent"
        UNKNOWN = "unknown"
        COMPLETE = "complete"
        REJECTED = "rejected"
        PARTIAL = "partial"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    wallet = models.ForeignKey("wallet.Wallet", on_delete=models.PROTECT, related_name="refunds")
    preview = models.OneToOneField(RefundPreview, on_delete=models.PROTECT, related_name="request")
    amount_minor = models.PositiveBigIntegerField()
    state = models.CharField(max_length=16, choices=State, default=State.REQUESTED)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "-pk"]
        indexes = [
            models.Index(fields=["wallet", "-created_at", "-id"]),
            models.Index(fields=["state", "created_at"]),
        ]
        constraints = [
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="refund_positive_amount")
        ]


class RefundDestinationReview(models.Model):
    class Change(models.TextChoices):
        BALANCE = "balance_changed"
        DESTINATION = "destination_changed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    wallet = models.ForeignKey("wallet.Wallet", on_delete=models.PROTECT)
    amount_minor = models.PositiveBigIntegerField()
    refund = models.OneToOneField(RefundRequest, null=True, on_delete=models.PROTECT)
    authorization = models.OneToOneField(RefundPreview, null=True, on_delete=models.PROTECT)
    change_reason = models.CharField(max_length=20, choices=Change, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["wallet", "amount_minor"],
                condition=Q(refund__isnull=True),
                name="refund_destination_review_open_amount",
            ),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0), name="refund_destination_review_positive"
            ),
        ]


class RefundPart(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    refund = models.ForeignKey(RefundRequest, on_delete=models.PROTECT, related_name="parts")
    source = models.ForeignKey(
        "wallet.FundingSource", on_delete=models.PROTECT, related_name="refund_parts"
    )
    destination = models.ForeignKey(RefundDestination, on_delete=models.PROTECT)
    consent = models.ForeignKey(RefundPreview, on_delete=models.PROTECT)
    hold = models.OneToOneField("wallet.Hold", on_delete=models.PROTECT)
    amount_minor = models.PositiveBigIntegerField()
    state = models.CharField(
        max_length=16, choices=RefundRequest.State, default=RefundRequest.State.REQUESTED
    )
    reason = models.CharField(max_length=500, blank=True)
    closed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["source__available_since", "source_id", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["refund", "source"], name="refund_part_source"),
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="refund_part_positive"),
        ]


class RefundAttempt(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    part = models.OneToOneField(RefundPart, on_delete=models.PROTECT, related_name="attempt")
    destination = models.ForeignKey(RefundDestination, on_delete=models.PROTECT)
    send_reference = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    started_at = models.DateTimeField(auto_now_add=True)
    reported_at = models.DateTimeField(null=True)
    reported_outcome = models.CharField(max_length=16, blank=True)


class RefundMatch(models.Model):
    attempt = models.OneToOneField(RefundAttempt, on_delete=models.PROTECT, related_name="match")
    verification_reference = models.CharField(max_length=120, unique=True)
    outcome = models.CharField(
        max_length=16, choices=[("complete", "Complete"), ("unsent", "Proven unsent")]
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    matched_at = models.DateTimeField(auto_now_add=True)


class RefundOperation(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=24)
    key = models.CharField(max_length=128)
    digest = models.CharField(max_length=64)
    refund = models.ForeignKey(RefundRequest, null=True, on_delete=models.PROTECT)
    part = models.ForeignKey(RefundPart, null=True, on_delete=models.PROTECT)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["actor", "action", "key"], name="refund_operation_key")
        ]
