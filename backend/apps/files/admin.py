from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import CatalogPhoto, FileObject, PhotoRendition


@admin.register(FileObject)
class FileMetadataAdmin(ReadOnlyInspectionAdmin):
    list_display = ("public_id", "owner", "purpose", "state", "created_at")
    list_filter = ("purpose", "state")
    list_select_related = ("owner",)
    search_fields = ("public_id", "owner__email")
    exclude = ("storage_key", "source_key", "checksum")
    inspection_note = "Metadata only. Use the authorized workflow to access private file content."


@admin.register(CatalogPhoto)
class CatalogPhotoAdmin(ReadOnlyInspectionAdmin):
    view_grant = "catalog.manage"
    list_display = ("file", "version", "cutout_state", "cutout_reason", "requested_at")
    list_filter = ("cutout_state", "version")
    list_select_related = ("file",)
    exclude = ("source_checksum",)
    inspection_note = "Read-only here. Choose the published version in Catalog Management."


@admin.register(PhotoRendition)
class PhotoRenditionAdmin(ReadOnlyInspectionAdmin):
    view_grant = "catalog.manage"
    list_display = ("photo", "version", "size", "width", "height", "transparent", "bytes")
    list_filter = ("version", "size")
    exclude = ("storage_key", "checksum")
    inspection_note = CatalogPhotoAdmin.inspection_note
