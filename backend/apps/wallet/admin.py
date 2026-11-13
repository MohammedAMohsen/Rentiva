from django.contrib import admin

from apps.accounts.access import has_grant

from .models import (
    FundingPayee,
    RefundAttempt,
    RefundDestination,
    RefundMatch,
    RefundOperation,
    RefundPart,
    RefundPreview,
    RefundRequest,
    SettlementCase,
    SettlementDecision,
    SettlementRevision,
)


@admin.register(
    SettlementCase,
    SettlementRevision,
    SettlementDecision,
    FundingPayee,
    RefundDestination,
    RefundPreview,
    RefundRequest,
    RefundPart,
    RefundAttempt,
    RefundMatch,
    RefundOperation,
)
class SettlementAdmin(admin.ModelAdmin):
    list_display = ("pk",)

    def has_view_permission(self, request, obj=None):
        return has_grant(request.user, "finance")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
