from django.urls import path
from rest_framework.routers import SimpleRouter

from .settlement_views import (
    SettlementHistoricalDetailView,
    SettlementHistoryView,
    SettlementOperationView,
    SettlementViewSet,
    StaffSettlementHistoricalDetailView,
    StaffSettlementHistoryView,
    StaffSettlementViewSet,
)
from .views import LedgerView, StaffTopUpViewSet, TopUpProofView, TopUpViewSet, WalletView

router = SimpleRouter(use_regex_path=False)
router.register("topups", TopUpViewSet, basename="topup")
router.register("staff/topups", StaffTopUpViewSet, basename="staff-topup")
router.register("settlements", SettlementViewSet, basename="settlement")
router.register("staff/settlements", StaffSettlementViewSet, basename="staff-settlement")

urlpatterns = [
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
