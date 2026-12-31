from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import (
    Brand,
    Category,
    EquipmentModel,
    ModelAccessory,
    ModelAlias,
    ModelImage,
    ModelPriceVersion,
    Package,
    PackageComponent,
    PackageVersion,
    SearchMiss,
    Sector,
    SpecDefinition,
    SpecValue,
    Tag,
)


@admin.register(
    Brand, Category, EquipmentModel, ModelPriceVersion, Package,
    PackageVersion, SearchMiss, Sector, SpecDefinition, Tag,
)
class CatalogAdmin(ReadOnlyInspectionAdmin):
    view_grant = "catalog.manage"
    list_display = ("__str__",)
    inspection_note = "Read-only here. Use Catalog Management to edit or publish catalog data."


@admin.register(ModelAccessory, ModelAlias, ModelImage, PackageComponent, SpecValue)
class CatalogDetailsAdmin(ReadOnlyInspectionAdmin):
    inspection_note = CatalogAdmin.inspection_note
