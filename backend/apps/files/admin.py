from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import FileObject


@admin.register(FileObject)
class FileMetadataAdmin(ReadOnlyInspectionAdmin):
    list_display = ("public_id", "owner", "purpose", "state", "created_at")
    list_filter = ("purpose", "state")
    list_select_related = ("owner",)
    search_fields = ("public_id", "owner__email")
    exclude = ("storage_key", "source_key", "checksum")
    inspection_note = "Metadata only. Use the authorized workflow to access private file content."
