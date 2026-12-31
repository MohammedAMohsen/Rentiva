from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import (
    Allocation,
    Booking,
    BookingChange,
    BookingLine,
    CapacityDemand,
    Cart,
    CartLine,
    EmergencyClosure,
    Inspection,
    InspectionPhoto,
    MergeIntent,
    OperationalIssue,
    OperationIntent,
    PickupCode,
    PriceSegment,
    Quote,
    RentalSlot,
    ReturnRecord,
    Revision,
    Unit,
    UnitBlock,
    UnitRepair,
)


@admin.register(Unit, UnitBlock, UnitRepair)
class InventoryAdmin(ReadOnlyInspectionAdmin):
    view_grant = "operations"
    inspection_note = "Read-only here. Use Operations to change inventory or availability."


@admin.register(
    Allocation, BookingChange, BookingLine, CapacityDemand, CartLine, EmergencyClosure,
    Inspection, InspectionPhoto, OperationalIssue, PriceSegment, Quote, RentalSlot,
    ReturnRecord, Revision,
)
class RentalHistoryAdmin(ReadOnlyInspectionAdmin):
    inspection_note = "Read-only here. Rental workflows validate availability and record changes."


@admin.register(Booking)
class BookingAdmin(RentalHistoryAdmin):
    list_display = ("number", "customer", "state", "created_at")
    list_filter = ("state",)
    search_fields = ("number", "id", "customer__email")
    list_select_related = ("customer",)


@admin.register(Cart)
class CartAdmin(RentalHistoryAdmin):
    exclude = ("guest_digest",)
    list_display = ("pk", "owner", "start_date", "end_date", "expires_at")
    list_select_related = ("owner",)


@admin.register(MergeIntent)
class MergeIntentAdmin(RentalHistoryAdmin):
    exclude = ("resolution_digest",)


@admin.register(OperationIntent)
class OperationIntentAdmin(RentalHistoryAdmin):
    exclude = ("key", "payload_digest")


@admin.register(PickupCode)
class PickupCodeAdmin(RentalHistoryAdmin):
    exclude = ("digest",)
