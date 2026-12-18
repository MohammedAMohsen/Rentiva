from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import (
    AccountingLock,
    AssistantSession,
    AssistantTurn,
    DailyBudget,
    QuotaBucket,
    UsageReservation,
)


@admin.register(AccountingLock, DailyBudget, UsageReservation)
class AssistantAccountingAdmin(ReadOnlyInspectionAdmin):
    inspection_note = "Read-only here. The assistant service manages limits and usage accounting."


@admin.register(QuotaBucket)
class QuotaBucketAdmin(AssistantAccountingAdmin):
    exclude = ("key",)


@admin.register(AssistantSession)
class AssistantSessionAdmin(AssistantAccountingAdmin):
    list_display = ("pk", "kind", "created_at", "ended_at", "turn_count")
    exclude = ("principal_key", "context", "selection")
    inspection_note = "Session metadata only. Conversation context and private keys are omitted."


@admin.register(AssistantTurn)
class AssistantTurnAdmin(AssistantAccountingAdmin):
    list_display = ("pk", "session", "status", "created_at", "elapsed_ms")
    list_select_related = ("session",)
