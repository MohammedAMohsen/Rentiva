from django.urls import path
from rest_framework.routers import SimpleRouter

from .cart_views import CartMergeView, CartView, QuoteCreateView, QuoteDetailView
from .views import UnitViewSet

router = SimpleRouter()
router.register("staff/units", UnitViewSet)

urlpatterns = [
    path("cart/", CartView.as_view(), name="cart"),
    path("cart/merge/", CartMergeView.as_view(), name="cart-merge"),
    path("cart/quote/", QuoteCreateView.as_view(), name="cart-quote"),
    path("quotes/<uuid:quote_id>/", QuoteDetailView.as_view(), name="quote-detail"),
] + router.urls
