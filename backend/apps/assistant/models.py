from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone


class AccountingLock(models.Model):
    id = models.PositiveSmallIntegerField(primary_key=True, default=1)


class QuotaBucket(models.Model):
    key = models.CharField(max_length=96)
    window = models.CharField(max_length=8)
    starts_at = models.DateTimeField()
    expires_at = models.DateTimeField(db_index=True)
    turns = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["key", "window", "starts_at"], name="assistant_quota_window_unique"
            ),
        ]


class DailyBudget(models.Model):
    day = models.DateField(primary_key=True)
    units = models.PositiveBigIntegerField(default=0)


class AssistantSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assistant_sessions",
    )
    principal_key = models.CharField(max_length=96, db_index=True)
    kind = models.CharField(max_length=8)
    context = models.JSONField(default=dict)
    selection = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now)
    last_active_at = models.DateTimeField(default=timezone.now, db_index=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    turn_count = models.PositiveSmallIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)

    @property
    def active(self):
        from datetime import timedelta

        now = timezone.now()
        return (
            self.ended_at is None
            and self.last_active_at > now - timedelta(minutes=30)
            and self.created_at > now - timedelta(hours=2)
        )


class AssistantTurn(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    session = models.ForeignKey(
        AssistantSession, null=True, blank=True, on_delete=models.SET_NULL, related_name="turns"
    )
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="assistant_turns",
    )
    status = models.CharField(max_length=24, default="active", db_index=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    deadline_at = models.DateTimeField(db_index=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    elapsed_ms = models.PositiveIntegerField(default=0)
    scenario = models.CharField(max_length=40, default="default")
    schema_version = models.CharField(max_length=32)
    round_count = models.PositiveSmallIntegerField(default=0)
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    units = models.PositiveBigIntegerField(default=0)


class UsageReservation(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    turn = models.ForeignKey(AssistantTurn, on_delete=models.CASCADE, related_name="reservations")
    budget = models.ForeignKey(DailyBudget, on_delete=models.PROTECT)
    created_at = models.DateTimeField(default=timezone.now)
    input_bound = models.PositiveIntegerField()
    output_bound = models.PositiveIntegerField()
    input_tokens = models.PositiveIntegerField()
    output_tokens = models.PositiveIntegerField()
    input_token_units = models.PositiveIntegerField()
    output_token_units = models.PositiveIntegerField()
    units = models.PositiveBigIntegerField()
    state = models.CharField(max_length=16, default="reserved")
