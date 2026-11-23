from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, extend_schema_view
from rest_framework import generics
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.operating import current_operating_version

from .content_serializers import (
    HeadquartersSerializer,
    PublicCatalogSnapshotPageSerializer,
    PublicCatalogSnapshotSerializer,
    PublicPageSerializer,
    PublicPageWriteSerializer,
)
from .models import EquipmentModel
from .queries import published_models


def public_pages():
    version = current_operating_version()
    if not version:
        return []
    # Validate saved configuration too: direct/legacy writes cannot widen this
    # public projection or publish malformed draft content.
    pages = []
    for raw in version.configuration.get("public_pages", []):
        serializer = PublicPageWriteSerializer(data=raw)
        if serializer.is_valid() and serializer.validated_data["published"]:
            page = serializer.data
            pages.append(
                {
                    "slug": page["slug"],
                    "title": page["title"],
                    "body": page["body"],
                    "version": version.pk,
                    "published_at": version.created_at,
                }
            )
    return sorted(pages, key=lambda page: page["slug"])


class PublicPageListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicPageSerializer
    queryset = EquipmentModel.objects.none()

    def get_queryset(self):
        return public_pages()


class PublicPageDetailView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicPageSerializer

    def get(self, request, slug, **kwargs):
        page = next((page for page in public_pages() if page["slug"] == slug), None)
        if page is None:
            raise NotFound()
        return Response(self.get_serializer(page).data)


class HeadquartersView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = HeadquartersSerializer

    def get(self, request, **kwargs):
        version = current_operating_version()
        config = version.configuration if version else {}
        calendar = config.get("calendar", {})
        fields = (
            "timezone",
            "workdays",
            "holidays",
            "opens",
            "closes",
            "pickup_start",
            "pickup_end",
            "return_due",
        )
        return Response(
            self.get_serializer(
                {
                    "version": version.pk if version else None,
                    **{
                        key: config.get(key)
                        for key in ("pickup_address", "pickup_directions", "contact_email")
                    },
                    "hours": {key: calendar.get(key) for key in fields},
                    "currency": config.get("currency"),
                }
            ).data
        )


@extend_schema_view(get=extend_schema(responses=PublicCatalogSnapshotPageSerializer))
class PublicCatalogSnapshotView(generics.ListAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = PublicCatalogSnapshotSerializer
    queryset = EquipmentModel.objects.none()
    throttle_scope = "search"

    def get_queryset(self):
        return (
            published_models()
            .only("pk", "slug", "names", "description", "guide")
            .order_by("slug", "pk")
        )

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        response.data["fetched_at"] = timezone.now().isoformat()
        response.data["offline_only"] = True
        response.data["requires_online_recheck"] = True
        # This projection has no account, prices, files, or live capacity.06 may
        # store it as an explicitly stale public snapshot, never as an offer.
        response["Cache-Control"] = "public, max-age=0, must-revalidate"
        return response


class PublicGuideView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = PublicCatalogSnapshotSerializer

    @extend_schema(responses=PublicCatalogSnapshotSerializer)
    def get(self, request, slug, **kwargs):
        model = get_object_or_404(published_models(), slug=slug)
        return Response(self.get_serializer(model).data)
