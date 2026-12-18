from django.contrib import admin

from apps.accounts.access import has_grant


class ReadOnlyInspectionAdmin(admin.ModelAdmin):
    """Expose records while leaving mutations to their domain workflows."""

    actions = None
    list_display = ("pk",)
    view_grant = None
    inspection_note = "Read-only here. Use the Rentiva workflow to make changes."

    @staticmethod
    def is_owner(request):
        user = request.user
        return user.is_active and user.is_staff and user.is_superuser and not user.is_banned

    def has_module_permission(self, request):
        return self.is_owner(request) or (
            self.view_grant is not None and super().has_module_permission(request)
        )

    def has_view_permission(self, request, obj=None):
        return self.is_owner(request) or (
            self.view_grant is not None and has_grant(request.user, self.view_grant)
        )

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        excluded = self.get_exclude(request, obj) or ()
        return tuple(field.name for field in self.model._meta.concrete_fields
                     if field.name not in excluded)

    def changelist_view(self, request, extra_context=None):
        context = {"subtitle": self.inspection_note, **(extra_context or {})}
        return super().changelist_view(request, extra_context=context)

    def change_view(self, request, object_id, form_url="", extra_context=None):
        context = {"subtitle": self.inspection_note, **(extra_context or {})}
        return super().change_view(request, object_id, form_url, context)
