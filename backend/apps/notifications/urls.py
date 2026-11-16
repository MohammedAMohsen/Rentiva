from django.urls import path

from .review_views import (
    DeliveryDetailView,
    DeliveryListView,
    DeliveryMatchesView,
    DeliveryMatchView,
    DeliveryStatusView,
)
from .views import (
    NotificationListView,
    NotificationPreferenceView,
    NotificationReadView,
    NotificationUnreadView,
)

urlpatterns = [path("notifications/", NotificationListView.as_view(), name="notifications")]
urlpatterns += [path("notifications/<int:notification_id>/read/", NotificationReadView.as_view())]
urlpatterns += [
    path("notifications/unread/", NotificationUnreadView.as_view()),
    path("notifications/preferences/", NotificationPreferenceView.as_view()),
    path("staff/deliveries/", DeliveryListView.as_view()),
    path("staff/deliveries/status/", DeliveryStatusView.as_view()),
    path("staff/deliveries/<int:delivery_id>/", DeliveryDetailView.as_view()),
    path("staff/deliveries/<int:delivery_id>/match/", DeliveryMatchView.as_view()),
    path("staff/deliveries/<int:delivery_id>/matches/", DeliveryMatchesView.as_view()),
]
