from django.contrib import admin

from .models import Assignment, Conversation, Message, MessageReceipt


@admin.register(Conversation, Message, Assignment, MessageReceipt)
class SupportAdmin(admin.ModelAdmin):
    def has_module_permission(self, request):
        return False

    def has_view_permission(self, request, obj=None):
        return False

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
