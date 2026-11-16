from django.contrib import admin

from apps.accounts.access import has_grant

from .models import Delivery, DeliveryAttempt, DeliveryReconciliation


class NotificationHistoryAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return has_grant(request.user, "notifications.review")

    def has_view_permission(self, request, obj=None):
        return has_grant(request.user, "notifications.review")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


for model in (Delivery, DeliveryAttempt, DeliveryReconciliation):
    admin.site.register(model, NotificationHistoryAdmin)
