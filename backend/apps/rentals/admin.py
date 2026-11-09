from django.contrib import admin

from apps.accounts.access import has_grant

from .models import Unit, UnitBlock


@admin.register(Unit, UnitBlock)
class InventoryAdmin(admin.ModelAdmin):
    def has_view_permission(self, request, obj=None):
        return has_grant(request.user, "operations")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
