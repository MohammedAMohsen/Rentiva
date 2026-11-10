from django.urls import path
from rest_framework.routers import SimpleRouter

from .views import LedgerView, StaffTopUpViewSet, TopUpProofView, TopUpViewSet, WalletView

router = SimpleRouter(use_regex_path=False)
router.register("topups", TopUpViewSet, basename="topup")
router.register("staff/topups", StaffTopUpViewSet, basename="staff-topup")

urlpatterns = [
    path("wallet/", WalletView.as_view(), name="wallet"),
    path("wallet/ledger/", LedgerView.as_view(), name="wallet-ledger"),
    path("topups/<uuid:topup_id>/proof/", TopUpProofView.as_view(), name="topup-proof"),
    *router.urls,
]
