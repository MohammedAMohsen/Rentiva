from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from apps.accounts.models import OperatingState

from .images import open_model_image
from .models import Brand, Category, EquipmentModel, Sector, SpecDefinition, Tag
from .queries import model_cards, model_details, published_models, published_packages, search_models
from .serializers import (
    BrandSerializer,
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


class CatalogListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    throttle_scope = "search"
    serializer_class = CatalogModelSerializer

    def get_queryset(self):
        filters = CatalogQuerySerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return search_models(model_cards(), filters.validated_data)

    @extend_schema(parameters=[CatalogQuerySerializer])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)


class CatalogDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    serializer_class = CatalogDetailSerializer
    lookup_field = "slug"

    def get_queryset(self):
        return model_details()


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
        return Response(self.get_serializer([items[slug] for slug in slugs], many=True).data)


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
        state = OperatingState.objects.select_related("active_version__policy").filter(pk=1).first()
        version = state.active_version if state else None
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
