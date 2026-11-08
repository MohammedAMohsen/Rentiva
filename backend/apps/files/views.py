from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, status
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import FileObject
from .serializers import FileSerializer, UploadSerializer
from .services import create_upload, open_download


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
        )
        return Response(FileSerializer(item).data, status=status.HTTP_202_ACCEPTED)


class FileDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = FileSerializer
    lookup_field = "public_id"
    lookup_url_kwarg = "file_id"

    def get_queryset(self):
        return FileObject.objects.filter(owner=self.request.user)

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
