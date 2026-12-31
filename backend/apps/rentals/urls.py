from django.urls import path, re_path
from rest_framework.routers import SimpleRouter

from .booking_views import (
    BookingDetailView,
    BookingListView,
    BookingOperationView,
    BookingTimelineView,
    PhoneQuoteView,
    QuoteListView,
)
from .cart_views import CartMergeView, CartView, QuoteCreateView, QuoteDetailView
from .change_views import (
    BookingChangeView,
    BookingPreviewView,
    CompanyInabilityView,
    CopyBookingView,
)
from .operation_views import (
    EmergencyClosureCancelView,
    EmergencyClosureView,
    InspectionPhotoDownloadView,
    InspectionPhotoReferenceView,
    OwnerOperationsView,
    PickupCodeView,
    StaffBookingViewSet,
    StaffCalendarView,
    StaffTodayView,
)
from .views import UnitViewSet

router = SimpleRouter()
router.register("staff/units", UnitViewSet)
router.register("staff/bookings", StaffBookingViewSet, basename="staff-bookings")

urlpatterns = [
    path("cart/", CartView.as_view(), name="cart"),
    path("cart/merge/", CartMergeView.as_view(), name="cart-merge"),
    path("cart/quote/", QuoteCreateView.as_view(), name="cart-quote"),
    path("quotes/", QuoteListView.as_view(), name="quote-list"),
    path("quotes/<uuid:quote_id>/", QuoteDetailView.as_view(), name="quote-detail"),
    path("staff/quotes/", PhoneQuoteView.as_view(), name="staff-quote-create"),
    path("bookings/", BookingListView.as_view(), name="bookings"),
    path("bookings/<uuid:booking_id>/", BookingDetailView.as_view(), name="booking-detail"),
    path(
        "bookings/<uuid:booking_id>/operations/", OwnerOperationsView.as_view(),
        name="booking-operations",
    ),
    path(
        "bookings/<uuid:booking_id>/pickup-code/", PickupCodeView.as_view(),
        name="booking-pickup-code",
    ),
    path("staff/today/", StaffTodayView.as_view(), name="staff-today"),
    path("staff/calendar/", StaffCalendarView.as_view(), name="staff-calendar"),
    path("staff/emergency-closures/", EmergencyClosureView.as_view(), name="emergency-closure"),
    path(
        "staff/emergency-closures/<int:closure_id>/cancel/",
        EmergencyClosureCancelView.as_view(),
        name="emergency-closure-cancel",
    ),
    path(
        "files/<uuid:file_id>/inspection-reference/", InspectionPhotoReferenceView.as_view(),
        name="inspection-photo-reference",
    ),
    path(
        "files/<uuid:file_id>/inspection-download/", InspectionPhotoDownloadView.as_view(),
        name="inspection-photo-download",
    ),
    path(
        "bookings/<uuid:booking_id>/preview/", BookingPreviewView.as_view(), name="booking-preview"
    ),
    path(
        "bookings/<uuid:booking_id>/changes/", BookingChangeView.as_view(), name="booking-changes"
    ),
    path(
        "staff/bookings/<uuid:booking_id>/inability/",
        CompanyInabilityView.as_view(),
        name="booking-company-inability",
    ),
    path("bookings/<uuid:booking_id>/copy/", CopyBookingView.as_view(), name="booking-copy"),
    path(
        "bookings/<uuid:booking_id>/revisions/",
        BookingTimelineView.as_view(),
        name="booking-timeline",
    ),
    re_path(
        r"^operations/(?P<key>[A-Za-z0-9_-]{1,128})/$",
        BookingOperationView.as_view(),
        name="operation-result",
    ),
] + router.urls
