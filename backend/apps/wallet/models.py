import uuid

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.db.models.functions import Upper


class Wallet(models.Model):
    owner = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    currency = models.CharField(max_length=3)
    exponent = models.PositiveSmallIntegerField()
    available_minor = models.PositiveBigIntegerField(default=0)
    held_minor = models.PositiveBigIntegerField(default=0)
    refundable_rent_minor = models.PositiveBigIntegerField(default=0)


class TopUpChannel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    institution = models.CharField(max_length=40)
    institution_name = models.CharField(max_length=100)
    receiving_account = models.CharField(max_length=40)
    beneficiary = models.CharField(max_length=120)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["active"], condition=Q(active=True), name="one_active_topup_channel"
            ),
        ]


class TopUpRequest(models.Model):
    class State(models.TextChoices):
        SUBMITTED = "submitted"
        NEEDS_MATCHING = "needs_matching"
        MATCHED = "matched"
        APPROVED = "approved"
        REJECTED = "rejected"
        CORRECTED = "corrected"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="topups")
    evidence = models.OneToOneField(
        "files.FileObject",
        on_delete=models.PROTECT,
        related_name="topup",
    )
    channel = models.ForeignKey(TopUpChannel, null=True, on_delete=models.PROTECT)
    requested_minor = models.PositiveBigIntegerField()
    submitted_reference = models.CharField(max_length=120)
    state = models.CharField(max_length=16, choices=State, default=State.SUBMITTED)
    rejection_reason = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    closed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["wallet", "-created_at", "-id"], name="topup_wallet_created_idx"),
            models.Index(fields=["state", "-created_at", "-id"], name="topup_queue_state_idx"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=Q(requested_minor__gt=0), name="topup_positive_amount"
            ),
        ]


class TransferReview(models.Model):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    topup = models.ForeignKey(TopUpRequest, on_delete=models.PROTECT, related_name="reviews")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    institution = models.CharField(max_length=40)
    receiving_account = models.CharField(max_length=40)
    reference = models.CharField(max_length=120, blank=True)
    currency = models.CharField(max_length=3)
    amount_minor = models.PositiveBigIntegerField(null=True)
    transferred_on = models.DateField(null=True)
    evidence_checksum = models.CharField(max_length=64)
    note = models.CharField(max_length=500, blank=True)
    customer_confirmed = models.BooleanField(default=False)
    matched = models.BooleanField()
    reviewed_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]


class VerifiedTransfer(models.Model):
    topup = models.OneToOneField(
        TopUpRequest,
        on_delete=models.PROTECT,
        related_name="verified_transfer",
    )
    review = models.OneToOneField(TransferReview, on_delete=models.PROTECT)
    institution = models.CharField(max_length=40)
    receiving_account = models.CharField(max_length=40)
    canonical_reference = models.CharField(max_length=120)
    amount_minor = models.PositiveBigIntegerField()
    verified_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            # One bank reference stays one transfer in any letter case.
            models.UniqueConstraint(
                "institution",
                "receiving_account",
                Upper("canonical_reference"),
                name="verified_transfer_identity",
            ),
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0) & ~Q(canonical_reference=""),
                name="verified_transfer_valid",
            ),
        ]


class FundingSource(models.Model):
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="sources")
    transfer = models.OneToOneField(VerifiedTransfer, on_delete=models.PROTECT)
    available_since = models.DateTimeField(auto_now_add=True)
    available_minor = models.PositiveBigIntegerField()
    held_minor = models.PositiveBigIntegerField(default=0)

    class Meta:
        indexes = [
            models.Index(
                fields=["wallet", "available_since", "id"],
                condition=Q(available_minor__gt=0),
                name="wallet_available_source_idx",
            ),
        ]


class LedgerEntry(models.Model):
    class Kind(models.TextChoices):
        TOPUP = "topup"
        TOPUP_CORRECTION = "topup_correction"
        RENT = "rent"
        RENT_REFUND = "rent_refund"
        HOLD = "hold"
        RELEASE = "release"
        SETTLEMENT = "settlement"
        SETTLEMENT_REFUND = "settlement_refund"
        EXTERNAL_REFUND = "external_refund"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="entries")
    operation_ref = models.UUIDField()
    kind = models.CharField(max_length=24, choices=Kind)
    delta_available = models.BigIntegerField()
    delta_held = models.BigIntegerField()
    original_entry = models.ForeignKey("self", null=True, on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [
            models.Index(fields=["wallet", "-created_at", "-id"], name="ledger_wallet_created_idx"),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=["wallet", "kind", "operation_ref"],
                name="ledger_unique_wallet_effect",
            ),
            models.CheckConstraint(
                condition=~Q(delta_available=0, delta_held=0),
                name="ledger_nonzero_effect",
            ),
        ]


class Hold(models.Model):
    class Kind(models.TextChoices):
        DEPOSIT = "deposit"
        EXTERNAL_REFUND = "external_refund"

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT, related_name="holds")
    kind = models.CharField(max_length=16, choices=Kind)
    subject_ref = models.UUIDField()
    remaining_minor = models.PositiveBigIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["wallet", "kind", "subject_ref"],
                name="hold_unique_subject",
            ),
        ]


class FundAllocation(models.Model):
    entry = models.ForeignKey(LedgerEntry, on_delete=models.PROTECT, related_name="allocations")
    source = models.ForeignKey(FundingSource, on_delete=models.PROTECT)
    hold = models.ForeignKey(Hold, null=True, on_delete=models.PROTECT, related_name="allocations")
    segment = models.ForeignKey("rentals.PriceSegment", null=True, on_delete=models.PROTECT)
    amount_minor = models.PositiveBigIntegerField()
    original_allocation = models.ForeignKey(
        "self", null=True, on_delete=models.PROTECT, related_name="reversals"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(amount_minor__gt=0), name="allocation_positive_amount"
            ),
        ]


class TopUpCorrection(models.Model):
    topup = models.OneToOneField(TopUpRequest, on_delete=models.PROTECT, related_name="correction")
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    entry = models.OneToOneField(LedgerEntry, null=True, on_delete=models.PROTECT)
    reversed_minor = models.PositiveBigIntegerField()
    remainder_minor = models.PositiveBigIntegerField()
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(reversed_minor__gt=0, entry__isnull=False)
                | Q(reversed_minor=0, entry__isnull=True, remainder_minor__gt=0),
                name="correction_reversal_entry",
            ),
        ]


class WalletAlert(models.Model):
    """A difference the finance team was told about. An open one is not repeated."""

    wallet = models.ForeignKey(Wallet, on_delete=models.PROTECT)
    signature = models.CharField(max_length=64)
    rows = models.JSONField(default=list)
    opened_at = models.DateTimeField()
    notified_at = models.DateTimeField(null=True)
    closed_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["wallet"], condition=Q(closed_at__isnull=True), name="wallet_one_open_alert"
            ),
        ]


from .refund_models import (  # noqa: E402,F401
    FundingPayee,
    RefundAttempt,
    RefundDestination,
    RefundDestinationReview,
    RefundMatch,
    RefundOperation,
    RefundPart,
    RefundPreview,
    RefundRequest,
)
from .settlement_models import (  # noqa: E402,F401
    Dispute,
    DisputeReview,
    IndependentSettlement,
    SettlementCase,
    SettlementDecision,
    SettlementLine,
    SettlementMovement,
    SettlementOperation,
    SettlementRevision,
)
