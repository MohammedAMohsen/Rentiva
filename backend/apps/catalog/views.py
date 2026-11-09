from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.operating import current_operating_version
from apps.rentals.quotes import date_availability

from .images import open_model_image
from .models import Brand, Category, EquipmentModel, Sector, SpecDefinition, Tag
from .queries import model_cards, model_details, published_models, published_packages, search_models
from .serializers import (
    BrandSerializer,
    CatalogDatesSerializer,
    CatalogDetailSerializer,
    CatalogModelSerializer,
    CatalogPackageSerializer,
    CatalogQuerySerializer,
    CategorySerializer,
    ComparisonSerializer,
    CurrentPolicySerializer,
    SectorSerializer,
    SpecificationSerializer,
    TagSerializer,
)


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


class CatalogListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    throttle_scope = "search"
    serializer_class = CatalogModelSerializer

    queryset = EquipmentModel.objects.none()

    @extend_schema(parameters=[CatalogQuerySerializer])
    def get(self, request, *args, **kwargs):
        filters = CatalogQuerySerializer(data=request.query_params)
        filters.is_valid(raise_exception=True)
        values = filters.validated_data
        queryset = search_models(model_cards(), values)
        page = self.paginate_queryset(queryset)
        check_catalog_dates(page, values)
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


class ComparisonView(generics.GenericAPIView):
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

    @extend_schema(responses={(200, "image/webp"): bytes, 304: None})
    def get(self, request, file_id, **kwargs):
        return open_model_image(request, file_id)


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
