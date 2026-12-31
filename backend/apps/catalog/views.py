from itertools import batched

from django.utils import timezone
from drf_spectacular.utils import (
    OpenApiParameter,
    OpenApiResponse,
    extend_schema,
    extend_schema_view,
)
from rest_framework import generics, serializers
from rest_framework.exceptions import APIException, NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.operating import current_operating_version
from apps.files.models import PhotoRendition
from apps.rentals.calendar import RentalSettingsUnavailable
from apps.rentals.quotes import date_availability

from .discovery import MAX_ALTERNATIVES, nearest_period, rented_with, similar_models
from .images import open_model_image
from .models import Brand, Category, EquipmentModel, Sector, SpecDefinition, Tag
from .pagination import CatalogSearchPagination
from .queries import model_cards, model_details, published_models, published_packages
from .search import search_catalog
from .search_misses import note_search
from .serializers import (
    AvailabilityOptionsSerializer,
    BrandSerializer,
    CatalogDatesSerializer,
    CatalogDetailSerializer,
    CatalogModelSerializer,
    CatalogPackageSerializer,
    CatalogQuerySerializer,
    CategorySerializer,
    ComparisonSerializer,
    CurrentPolicySerializer,
    RequiredDatesSerializer,
    SectorSerializer,
    SpecificationSerializer,
    TagSerializer,
)

# Each batch gets its own time and work limit, so a large catalog cannot exhaust one.
AVAILABILITY_BATCH = 50


class AvailabilityVerificationUnavailable(APIException):
    status_code = 503
    default_code = "availability_verification_unavailable"
    default_detail = "Availability for the full set of matching equipment could not be verified."


def check_catalog_dates(items, dates):
    if "start_date" not in dates:
        return
    now = timezone.now()
    version = current_operating_version()
    _, _, _, results = date_availability(
        version.configuration if version else {},
        [(item, dates.get("quantity", 1)) for item in items],
        dates["start_date"],
        dates["end_date"],
        now,
    )
    for item in items:
        item.availability = results[item.pk].status
        item.verified_quantity = results[item.pk].verified_quantity
        item.availability_checked_at = now


def available_models(queryset, dates):
    candidates = list(queryset)
    try:
        for batch in batched(candidates, AVAILABILITY_BATCH, strict=False):
            check_catalog_dates(batch, dates)
    except RentalSettingsUnavailable as error:
        raise AvailabilityVerificationUnavailable() from error
    if any(item.availability not in ("available", "unavailable") for item in candidates):
        raise AvailabilityVerificationUnavailable()
    return [item for item in candidates if item.availability == "available"]


class CatalogListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    throttle_scope = "search"
    serializer_class = CatalogModelSerializer
    pagination_class = CatalogSearchPagination

    queryset = EquipmentModel.objects.none()

    @extend_schema(
        parameters=[CatalogQuerySerializer],
        description=(
            "Words are matched as written. When nothing matches, the search tolerates "
            "typing mistakes, and match_quality tells how well the results answer. "
            "With available_only=true, verify every matching model, then paginate those "
            "verified available. Both dates are required. An incomplete verification "
            "does not return a count or partial results."
        ),
        responses={
            200: CatalogModelSerializer(many=True),
            400: OpenApiResponse(
                response={"type": "object"}, description="Invalid query fields."
            ),
            503: OpenApiResponse(
                response={
                    "type": "object",
                    "required": ["detail", "code"],
                    "properties": {
                        "detail": {"type": "string"},
                        "code": {
                            "type": "string",
                            "enum": [
                                AvailabilityVerificationUnavailable.default_code,
                                RentalSettingsUnavailable.default_code,
                            ],
                        },
                    },
                },
                description="Availability filtering or date annotation was inconclusive.",
            ),
        },
    )
    def get(self, request, *args, **kwargs):
        filters = CatalogQuerySerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        queryset, quality = search_catalog(model_cards(), values)
        self.paginator.match_quality = quality
        if values["available_only"]:
            page = self.paginate_queryset(available_models(queryset, values))
        else:
            page = self.paginate_queryset(queryset)
            check_catalog_dates(page, values)
        if self.paginator.page.number == 1:
            note_search(values, quality)
        return self.get_paginated_response(self.get_serializer(page, many=True).data)


class CatalogDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = CatalogDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return model_details()

    @extend_schema(parameters=[CatalogDatesSerializer])
    def get(self, request, *args, **kwargs):
        dates = CatalogDatesSerializer(data=request.query_params)
        dates.is_valid(raise_exception=True)
        item = self.get_object()
        check_catalog_dates([item], dates.validated_data)
        return Response(self.get_serializer(item).data)


class CatalogAvailabilityView(generics.GenericAPIView):
    """Answer "is it available then?" and, when it is not, "what can I do instead?"."""

    permission_classes = [AllowAny]
    throttle_scope = "search"
    serializer_class = AvailabilityOptionsSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return model_cards()

    @extend_schema(parameters=[RequiredDatesSerializer])
    def get(self, request, *args, **kwargs):
        query = RequiredDatesSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        dates = query.validated_data
        item = self.get_object()
        check_catalog_dates([item], dates)
        item.next_available, item.searched_until, item.alternatives = None, None, []
        if item.availability == "unavailable":
            item.next_available, item.searched_until = nearest_period(
                current_operating_version().configuration, item, dates, timezone.now()
            )
            similar = list(similar_models(item)[:AVAILABILITY_BATCH])
            check_catalog_dates(similar, dates)
            item.alternatives = [
                model for model in similar if model.availability == "available"
            ][:MAX_ALTERNATIVES]
        return Response(self.get_serializer(item).data)


class CatalogRentedWithView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    pagination_class = None
    serializer_class = CatalogModelSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return published_models()

    @extend_schema(
        parameters=[CatalogDatesSerializer], responses=CatalogModelSerializer(many=True)
    )
    def get(self, request, *args, **kwargs):
        dates = CatalogDatesSerializer(data=request.query_params)
        dates.is_valid(raise_exception=True)
        items = list(rented_with(self.get_object()))
        check_catalog_dates(items, dates.validated_data)
        return Response(self.get_serializer(items, many=True).data)


class ComparisonView(generics.GenericAPIView):
    pagination_class = None
    queryset = EquipmentModel.objects.none()
    throttle_scope = "search"
    permission_classes = [AllowAny]
    serializer_class = CatalogDetailSerializer

    @extend_schema(parameters=[ComparisonSerializer], responses=CatalogDetailSerializer(many=True))
    def get(self, request, **kwargs):
        query = ComparisonSerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        slugs = query.validated_data["models"]
        items = {item.slug: item for item in model_details().filter(slug__in=slugs)}
        if len(items) != len(slugs):
            raise NotFound()
        ordered = [items[slug] for slug in slugs]
        check_catalog_dates(ordered, query.validated_data)
        return Response(self.get_serializer(ordered, many=True).data)


class CatalogSectorView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = SectorSerializer
    queryset = Sector.objects.filter(published=True)


@extend_schema_view(
    get=extend_schema(
        parameters=[
            OpenApiParameter(
                "sector",
                {"type": "string", "maxLength": 80, "pattern": r"^[-a-zA-Z0-9_]+$"},
                description="Return categories in the published sector with this slug.",
            )
        ]
    )
)
class CatalogCategoryView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = CategorySerializer

    def get_queryset(self):
        queryset = Category.objects.filter(sector__published=True, archived=False)
        if "sector" in self.request.query_params:
            slug = serializers.SlugField(max_length=80).run_validation(
                self.request.query_params["sector"]
            )
            queryset = queryset.filter(sector__slug=slug)
        return queryset


class CatalogBrandView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = BrandSerializer

    def get_queryset(self):
        return Brand.objects.filter(equipment__in=published_models().order_by()).distinct()


class CatalogTagView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = TagSerializer

    def get_queryset(self):
        return Tag.objects.filter(equipment__in=published_models().order_by()).distinct()


@extend_schema_view(
    get=extend_schema(
        parameters=[
            OpenApiParameter(
                "category",
                {"type": "string", "maxLength": 80, "pattern": r"^[-a-zA-Z0-9_]+$"},
                description="Return filterable specifications for the category with this slug.",
            )
        ]
    )
)
class CatalogSpecificationView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = SpecificationSerializer

    def get_queryset(self):
        queryset = SpecDefinition.objects.filter(
            category__equipment__in=published_models().order_by(),
            filterable=True,
        ).distinct()
        if "category" in self.request.query_params:
            slug = serializers.SlugField(max_length=80).run_validation(
                self.request.query_params["category"]
            )
            queryset = queryset.filter(category__slug=slug)
        return queryset


class CatalogPackageListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = CatalogPackageSerializer

    def get_queryset(self):
        return published_packages()


class CatalogPackageDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = CatalogPackageSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return published_packages()


class CatalogImageView(generics.GenericAPIView):
    permission_classes = [AllowAny]

    size = PhotoRendition.Size.SMALL

    @extend_schema(responses={(200, "image/webp"): bytes, 304: None})
    def get(self, request, file_id, **kwargs):
        return open_model_image(request, file_id, self.size)


class CurrentPolicyView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = CurrentPolicySerializer

    @extend_schema(responses=CurrentPolicySerializer)
    def get(self, request, **kwargs):
        version = current_operating_version()
        configuration = version.configuration if version else {}
        return Response(
            self.get_serializer(
                {
                    "policy": version.policy if version else None,
                    "pickup": {
                        key: configuration.get(key)
                        for key in (
                            "pickup_address",
                            "pickup_directions",
                            "contact_email",
                        )
                    },
                }
            ).data
        )
