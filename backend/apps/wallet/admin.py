from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import (
    Dispute,
    DisputeReview,
    FundAllocation,
    FundingPayee,
    FundingSource,
    Hold,
    IndependentSettlement,
    LedgerEntry,
    RefundAttempt,
    RefundDestination,
    RefundDestinationReview,
    RefundMatch,
    RefundOperation,
    RefundPart,
    RefundPreview,
    RefundRequest,
    SettlementCase,
    SettlementDecision,
    SettlementLine,
    SettlementMovement,
    SettlementOperation,
    SettlementRevision,
    TopUpChannel,
    TopUpCorrection,
    TopUpRequest,
    TransferReview,
    VerifiedTransfer,
    Wallet,
    WalletAlert,
)


class FinancialHistoryAdmin(ReadOnlyInspectionAdmin):
    inspection_note = "Read-only here. Finance workflows preserve balances and audit history."


@admin.register(
    SettlementCase, SettlementRevision, SettlementDecision, FundingPayee, RefundDestination,
    RefundPreview, RefundRequest, RefundPart, RefundAttempt, RefundMatch, RefundOperation,
)
class SettlementAdmin(FinancialHistoryAdmin):
    view_grant = "finance"


admin.site.register((
    Dispute, DisputeReview, FundingSource, FundAllocation, Hold, IndependentSettlement,
    RefundDestinationReview, SettlementLine, SettlementMovement, SettlementOperation,
    TopUpChannel, TopUpCorrection, TransferReview, VerifiedTransfer,
    WalletAlert,
), FinancialHistoryAdmin)


@admin.register(Wallet)
class WalletAdmin(FinancialHistoryAdmin):
    list_display = ("owner", "currency", "available_minor", "held_minor")
    list_select_related = ("owner",)
    search_fields = ("owner__email",)


@admin.register(LedgerEntry)
class LedgerEntryAdmin(FinancialHistoryAdmin):
    list_display = ("public_id", "wallet", "kind", "delta_available", "delta_held", "created_at")
    list_select_related = ("wallet",)
    list_filter = ("kind",)
    search_fields = ("public_id", "wallet__owner__email")


@admin.register(TopUpRequest)
class TopUpAdmin(FinancialHistoryAdmin):
    list_display = ("public_id", "wallet", "state", "requested_minor", "created_at")
    list_select_related = ("wallet",)
    list_filter = ("state",)
    search_fields = ("public_id", "wallet__owner__email")
