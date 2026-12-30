from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import (
    BookingThreat,
    Delivery,
    DeliveryAttempt,
    DeliveryReconciliation,
    Event,
    Notification,
    Receipt,
    Reminder,
    SecurityMessage,
)


class NotificationHistoryAdmin(ReadOnlyInspectionAdmin):
    view_grant = "notifications.review"
    inspection_note = "Read-only here. Delivery review and retries use the notification workflow."

    def has_module_permission(self, request):
        return self.has_view_permission(request)


@admin.register(Delivery)
class DeliveryAdmin(NotificationHistoryAdmin):
    list_display = ("pk", "notification", "channel", "state", "outcome", "due_at")
    list_filter = ("channel", "state")
    list_select_related = ("notification",)
    exclude = ("queue_token", "payload_digest")


admin.site.register((DeliveryAttempt, DeliveryReconciliation), NotificationHistoryAdmin)


@admin.register(BookingThreat, Event, Notification, Receipt, Reminder)
class NotificationRecordAdmin(ReadOnlyInspectionAdmin):
    inspection_note = NotificationHistoryAdmin.inspection_note


@admin.register(SecurityMessage)
class SecurityMessageAdmin(NotificationRecordAdmin):
    exclude = ("state_digest", "token_timestamp")
