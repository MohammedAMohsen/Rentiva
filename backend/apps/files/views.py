from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import has_grant
from apps.accounts.permissions import CanManageCatalog

from .models import FileObject
from .serializers import FileSerializer, UploadSerializer
from .services import create_upload, open_catalog_preview, open_download


class FileUploadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UploadSerializer
    parser_classes = [MultiPartParser, FormParser]
    throttle_scope = "file_upload"

    @extend_schema(responses={202: FileSerializer})
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = create_upload(
            request.user,
            serializer.validated_data["file"],
            serializer.validated_data["purpose"],
            booking_id=serializer.validated_data.get("booking_id"),
        )
        return Response(FileSerializer(item).data, status=status.HTTP_202_ACCEPTED)


class FileDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = FileSerializer
    lookup_field = "public_id"
    lookup_url_kwarg = "file_id"

    def get_queryset(self):
        queryset = FileObject.objects.filter(owner=self.request.user)
        if not has_grant(self.request.user, "catalog.manage"):
            queryset = queryset.exclude(purpose=FileObject.Purpose.CATALOG_IMAGE)
        if not has_grant(self.request.user, "operations"):
            queryset = queryset.exclude(purpose=FileObject.Purpose.INSPECTION_PHOTO)
        return queryset

    def retrieve(self, request, *args, **kwargs):
        response = super().retrieve(request, *args, **kwargs)
        if response.data["state"] == FileObject.State.REJECTED:
            response.status_code = 422
        return response


class FileDownloadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = FileSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter(
                "X-File-Reference",
                str,
                OpenApiParameter.HEADER,
                required=True,
            )
        ],
        responses={(200, "image/webp"): bytes},
    )
    def get(self, request, file_id, **kwargs):
        return open_download(request.user, file_id, request.headers.get("X-File-Reference", ""))


class CatalogPreviewView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = FileSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("X-File-Reference", str, OpenApiParameter.HEADER, required=True),
        ],
        responses={(200, "image/webp"): bytes},
    )
    def get(self, request, file_id, **kwargs):
        return open_catalog_preview(
            request.user, file_id, request.headers.get("X-File-Reference", ""),
        )
