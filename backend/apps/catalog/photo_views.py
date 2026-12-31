from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import generics
from rest_framework.exceptions import NotFound
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import CanManageCatalog
from apps.files.models import CatalogPhoto

from .photos import (
    choose_version,
    open_preview,
    photo_details,
    request_cutout,
    visible_photos,
)
from .staff_serializers import PhotoSerializer, PhotoVersionSerializer


class PhotoView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = PhotoSerializer

    def respond(self, photo):
        details = photo_details(photo, self.request.user, self.request)
        return Response(self.get_serializer(details).data)

    def get(self, request, file_id, **kwargs):
        photo = (
            CatalogPhoto.objects.select_related("file")
            .filter(file__in=visible_photos(request.user), file__public_id=file_id)
            .first()
        )
        if photo is None:
            raise NotFound()
        return self.respond(photo)

    @extend_schema(
        request=PhotoVersionSerializer,
        responses={
            200: PhotoSerializer,
            409: OpenApiResponse(description="cutout_not_ready: there is no cutout to choose."),
        },
    )
    def patch(self, request, file_id, **kwargs):
        serializer = PhotoVersionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        photo = choose_version(request.user, file_id, serializer.validated_data["version"])
        return self.respond(photo)


class PhotoCutoutView(PhotoView):
    http_method_names = ["post", "options"]
    throttle_scope = "file_upload"

    @extend_schema(request=None, responses=PhotoSerializer)
    def post(self, request, file_id, **kwargs):
        return self.respond(request_cutout(request.user, file_id))


class PhotoPreviewView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = PhotoSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("X-File-Reference", str, OpenApiParameter.HEADER, required=True),
            OpenApiParameter(
                "photo_version", str, OpenApiParameter.PATH, enum=CatalogPhoto.Version.values,
            ),
        ],
        responses={(200, "image/webp"): bytes},
    )
    def get(self, request, file_id, photo_version, **kwargs):
        reference = request.headers.get("X-File-Reference", "")
        return open_preview(request.user, file_id, photo_version, reference)
