from django.urls import path
from rest_framework.routers import SimpleRouter

from .refund_views import (
    DestinationReviewViewSet,
    RefundDestinationView,
    RefundFinanceReportView,
    RefundOperationView,
    RefundSourceView,
    RefundViewSet,
    StaffDestinationReviewViewSet,
    StaffRefundPartViewSet,
    StaffRefundViewSet,
)
from .settlement_views import (
    SettlementHistoricalDetailView,
    SettlementHistoryView,
    SettlementOperationView,
    SettlementViewSet,
    StaffSettlementHistoricalDetailView,
    StaffSettlementHistoryView,
    StaffSettlementViewSet,
)
from .views import (
    LedgerView,
    StaffTopUpViewSet,
    TopUpChannelSettingsView,
    TopUpInstructionsView,
    TopUpProofView,
    TopUpViewSet,
    WalletView,
)

router = SimpleRouter(use_regex_path=False)
router.register("topups", TopUpViewSet, basename="topup")
router.register("staff/topups", StaffTopUpViewSet, basename="staff-topup")
router.register("settlements", SettlementViewSet, basename="settlement")
router.register("staff/settlements", StaffSettlementViewSet, basename="staff-settlement")

router.register(
    "refund-destination-reviews", DestinationReviewViewSet, basename="refund-destination-review"
)
router.register(
    "staff/refund-destination-reviews",
    StaffDestinationReviewViewSet,
    basename="staff-refund-destination-review",
)
router.register("refunds", RefundViewSet, basename="refund")
router.register("staff/refunds", StaffRefundViewSet, basename="staff-refund")
router.register("staff/refund-parts", StaffRefundPartViewSet, basename="staff-refund-part")

urlpatterns = [
    path("topups/instructions/", TopUpInstructionsView.as_view()),
    path("staff/topup-channel/", TopUpChannelSettingsView.as_view()),
    path("staff/refund-sources/", RefundSourceView.as_view()),
    path("staff/refund-sources/<int:source_id>/destination/", RefundDestinationView.as_view()),
    path("staff/refund-report/", RefundFinanceReportView.as_view()),
    path("refunds/operations/<slug:key>/", RefundOperationView.as_view()),
    path("staff/settlements/<uuid:case_id>/revisions/", StaffSettlementHistoryView.as_view()),
    path(
        "staff/settlements/<uuid:case_id>/revisions/<uuid:revision_id>/",
        StaffSettlementHistoricalDetailView.as_view(),
    ),
    path("settlements/operations/<slug:key>/", SettlementOperationView.as_view()),
    path("settlements/<uuid:case_id>/revisions/", SettlementHistoryView.as_view()),
    path(
        "settlements/<uuid:case_id>/revisions/<uuid:revision_id>/",
        SettlementHistoricalDetailView.as_view(),
    ),
    path("wallet/", WalletView.as_view(), name="wallet"),
    path("wallet/ledger/", LedgerView.as_view(), name="wallet-ledger"),
    path("topups/<uuid:topup_id>/proof/", TopUpProofView.as_view(), name="topup-proof"),
    *router.urls,
]
