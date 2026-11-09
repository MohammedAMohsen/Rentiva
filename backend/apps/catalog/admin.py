from django.contrib import admin

from apps.accounts.access import has_grant

from .models import (
    Brand,
    Category,
    EquipmentModel,
    ModelPriceVersion,
    Package,
    PackageVersion,
    Sector,
    SpecDefinition,
    Tag,
)


@admin.register(
    Brand,
    Category,
    EquipmentModel,
    ModelPriceVersion,
    Package,
    PackageVersion,
    Sector,
    SpecDefinition,
    Tag,
)
class CatalogAdmin(admin.ModelAdmin):
    def has_view_permission(self, request, obj=None):
        return has_grant(request.user, "catalog.manage")

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
