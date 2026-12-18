from django.contrib import admin

from config.admin_inspection import ReadOnlyInspectionAdmin

from .models import (
    Assignment,
    Attachment,
    Conversation,
    Message,
    MessageCursor,
    MessageReceipt,
    SupportPreference,
)


@admin.register(Assignment, Attachment, MessageCursor, MessageReceipt, SupportPreference)
class SupportAdmin(ReadOnlyInspectionAdmin):
    inspection_note = "Read-only here. Support workflows handle replies, assignment and receipts."


@admin.register(Conversation)
class ConversationAdmin(SupportAdmin):
    list_display = ("pk", "owner", "state", "created_at")
    list_select_related = ("owner",)


@admin.register(Message)
class MessageAdmin(SupportAdmin):
    list_display = ("pk", "conversation", "sender", "internal", "created_at")
    list_select_related = ("conversation", "sender")
    exclude = ("client_key",)
