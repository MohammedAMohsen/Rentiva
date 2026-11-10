from django.urls import path, re_path
from rest_framework.routers import SimpleRouter

from .booking_views import (
    BookingDetailView,
    BookingListView,
    BookingOperationView,
    PhoneQuoteView,
    QuoteListView,
)
from .cart_views import CartMergeView, CartView, QuoteCreateView, QuoteDetailView
from .views import UnitViewSet

router = SimpleRouter()
router.register("staff/units", UnitViewSet)

urlpatterns = [
    path("cart/", CartView.as_view(), name="cart"),
    path("cart/merge/", CartMergeView.as_view(), name="cart-merge"),
    path("cart/quote/", QuoteCreateView.as_view(), name="cart-quote"),
    path("quotes/", QuoteListView.as_view(), name="quote-list"),
    path("quotes/<uuid:quote_id>/", QuoteDetailView.as_view(), name="quote-detail"),
    path("staff/quotes/", PhoneQuoteView.as_view(), name="staff-quote-create"),
    path("bookings/", BookingListView.as_view(), name="bookings"),
    path("bookings/<uuid:booking_id>/", BookingDetailView.as_view(), name="booking-detail"),
    re_path(
        r"^operations/(?P<key>[A-Za-z0-9_-]{1,128})/$",
        BookingOperationView.as_view(),
        name="operation-result",
    ),
] + router.urls
