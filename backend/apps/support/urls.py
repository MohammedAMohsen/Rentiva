from django.urls import path

from . import views

urlpatterns = [
    path(
        "conversations/<uuid:conversation_id>/messages/<uuid:message_id>/",
        views.MessageDetailView.as_view(),
    ),
    path(
        "staff/conversations/<uuid:conversation_id>/preservation/", views.PreservationView.as_view()
    ),
    path("conversations/", views.ConversationListView.as_view(), name="conversation-list"),
    path("conversations/<uuid:conversation_id>/", views.ConversationDetailView.as_view()),
    path("conversations/<uuid:conversation_id>/messages/", views.MessageView.as_view()),
    path("conversations/<uuid:conversation_id>/receipts/", views.ReceiptView.as_view()),
    path("conversations/<uuid:conversation_id>/state/", views.StateView.as_view()),
    path("staff/conversations/", views.QueueView.as_view()),
    path("staff/conversations/<uuid:conversation_id>/assign/", views.AssignmentView.as_view()),
    path("staff/conversations/<uuid:conversation_id>/notes/", views.NoteView.as_view()),
    path("support/hours/", views.SupportHoursView.as_view()),
    path("support/preferences/", views.PreferenceView.as_view()),
    path("support/attachments/<uuid:file_id>/", views.AttachmentView.as_view()),
    path(
        "support/attachments/<uuid:file_id>/download/",
        views.AttachmentDownloadView.as_view(),
        name="support-attachment-download",
    ),
]
