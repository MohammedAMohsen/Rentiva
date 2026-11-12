import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q


class SettlementCase(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    booking = models.ForeignKey("rentals.Booking", on_delete=models.PROTECT)
    allocation = models.OneToOneField("rentals.Allocation", on_delete=models.PROTECT)
    current_revision = models.ForeignKey(
        "SettlementRevision", null=True, on_delete=models.PROTECT, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-pk"]


class SettlementRevision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    case = models.ForeignKey(SettlementCase, on_delete=models.PROTECT, related_name="revisions")
    sequence = models.PositiveIntegerField()
    previous_revision = models.OneToOneField("self", null=True, on_delete=models.PROTECT)
    inspection = models.ForeignKey("rentals.Inspection", on_delete=models.PROTECT)
    calendar = models.ForeignKey("accounts.OperatingVersion", on_delete=models.PROTECT)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500)
    published_at = models.DateTimeField()
    deadline_exclusive_at = models.DateTimeField()
    deadline_local_date = models.DateField()
    timezone = models.CharField(max_length=64)
    total_minor = models.PositiveBigIntegerField()
    held_minor = models.PositiveBigIntegerField()
    independent_minor = models.PositiveBigIntegerField()
    review_due = models.BooleanField(default=False)

    class Meta:
        ordering = ["-sequence"]
        indexes = [models.Index(fields=["review_due", "deadline_exclusive_at"])]
        constraints = [
            models.UniqueConstraint(fields=["case", "sequence"], name="settlement_case_sequence"),
            models.CheckConstraint(
                condition=Q(sequence__gt=0), name="settlement_positive_sequence"
            ),
            models.CheckConstraint(
                condition=Q(deadline_exclusive_at__gt=F("published_at")),
                name="settlement_future_deadline",
            ),
        ]


class SettlementLine(models.Model):
    class Kind(models.TextChoices):
        LATE = "late"
        DAMAGED = "damaged"
        MISSING = "missing"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.ForeignKey(SettlementRevision, on_delete=models.PROTECT, related_name="lines")
    kind = models.CharField(max_length=12, choices=Kind)
    amount_minor = models.PositiveBigIntegerField()
    rationale = models.CharField(max_length=500)
    facts = models.JSONField(default=dict)
    evidence = models.ManyToManyField("rentals.InspectionPhoto")

    class Meta:
        ordering = ["kind", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["revision", "kind"], name="settlement_line_kind"),
        ]


class Dispute(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.ForeignKey(
        SettlementRevision, on_delete=models.PROTECT, related_name="disputes"
    )
    amount_minor = models.PositiveBigIntegerField()
    lines = models.JSONField()
    reason = models.CharField(max_length=500)
    created_at = models.DateTimeField()
    resolved_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ["created_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["revision"], name="one_dispute_per_revision"),
            models.CheckConstraint(condition=Q(amount_minor__gt=0), name="dispute_positive_amount"),
        ]


class SettlementDecision(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    revision = models.OneToOneField(
        SettlementRevision, on_delete=models.PROTECT, related_name="decision"
    )
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    assessed_minor = models.PositiveBigIntegerField()
    rationale = models.CharField(max_length=500)
    decided_at = models.DateTimeField()

    class Meta:
        ordering = ["-decided_at", "-pk"]


class DisputeReview(models.Model):
    dispute = models.ForeignKey(Dispute, on_delete=models.PROTECT, related_name="reviews")
    reviewed_revision = models.ForeignKey(SettlementRevision, on_delete=models.PROTECT)
    decision = models.ForeignKey(SettlementDecision, null=True, on_delete=models.PROTECT)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["dispute", "reviewed_revision"], name="dispute_review_revision"
            )
        ]


class IndependentSettlement(models.Model):
    case = models.OneToOneField(
        SettlementCase, on_delete=models.PROTECT, related_name="independent"
    )
    originating_revision = models.ForeignKey(
        SettlementRevision, on_delete=models.PROTECT, related_name="+"
    )
    current_assessment_revision = models.ForeignKey(
        SettlementRevision, on_delete=models.PROTECT, related_name="+"
    )
    amount_minor = models.PositiveBigIntegerField()
    collected_minor = models.PositiveBigIntegerField(default=0)
    state = models.CharField(
        max_length=16,
        choices=[
            ("under_review", "Under review"),
            ("disputed", "Disputed"),
            ("due", "Due"),
            ("closed", "Closed"),
        ],
    )

    class Meta:
        ordering = ["pk"]


class SettlementMovement(models.Model):
    revision = models.ForeignKey(
        SettlementRevision, on_delete=models.PROTECT, related_name="movements"
    )
    decision = models.ForeignKey(SettlementDecision, null=True, on_delete=models.PROTECT)
    entry = models.OneToOneField("wallet.LedgerEntry", on_delete=models.PROTECT)

    class Meta:
        ordering = ["entry_id", "pk"]


class SettlementOperation(models.Model):
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    action = models.CharField(max_length=16)
    key = models.CharField(max_length=128)
    digest = models.CharField(max_length=64)
    result_ref = models.UUIDField(null=True)

    class Meta:
        ordering = ["pk"]
        constraints = [
            models.UniqueConstraint(
                fields=["actor", "action", "key"], name="settlement_operation_key"
            )
        ]
