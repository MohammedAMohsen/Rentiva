from django.urls import path

from .views import FileDetailView, FileDownloadView, FileUploadView

urlpatterns = [
    path("files/", FileUploadView.as_view(), name="file-upload"),
    path("files/<uuid:file_id>/", FileDetailView.as_view(), name="file-detail"),
    path("files/<uuid:file_id>/download/", FileDownloadView.as_view(), name="file-download"),
]
