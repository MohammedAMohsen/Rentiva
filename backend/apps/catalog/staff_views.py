from django.db.models import Prefetch
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import CanManageCatalog

from .images import link_model_image, unlink_model_image
from .models import (
    Brand,
    Category,
    EquipmentModel,
    ModelImage,
    Package,
    SearchMiss,
    Sector,
    SpecDefinition,
    Tag,
)
from .search_misses import dismiss_miss
from .serializers import (
    BrandSerializer,
    CategorySerializer,
    SectorSerializer,
    SpecificationSerializer,
    TagSerializer,
)
from .services import (
    archive_category,
    publish_price,
    save_category,
    save_equipment,
    save_label,
    save_package,
    save_specification,
    set_model_status,
    set_package_status,
)
from .staff_serializers import (
    ModelImageWriteSerializer,
    ModelStatusSerializer,
    ModelWriteSerializer,
    PackageWriteSerializer,
    PriceVersionSerializer,
    SearchMissQuerySerializer,
    SearchMissSerializer,
    StaffImageSerializer,
    StaffModelSerializer,
    StaffPackageSerializer,
)


class SearchMissViewSet(
    mixins.ListModelMixin, mixins.DestroyModelMixin, viewsets.GenericViewSet
):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = SearchMissSerializer
    queryset = SearchMiss.objects.all()
    lookup_value_regex = r"[0-9]{1,18}"

    @extend_schema(
        parameters=[SearchMissQuerySerializer],
        description=(
            "Words searched without filters that found nothing (none) or only a guess "
            "(weak), the most frequent first. Add the missing name as an alias of the "
            "equipment, then remove the row. Who searched is never saved."
        ),
    )
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def filter_queryset(self, queryset):
        if self.action != "list":
            return queryset
        filters = SearchMissQuerySerializer(data=self.request.query_params)
        filters.is_valid(raise_exception=True)
        return queryset.filter(**filters.validated_data)

    def perform_destroy(self, instance):
        dismiss_miss(self.request.user, instance.pk)


class SectorViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = SectorSerializer
    queryset = Sector.objects.all()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_create(self, serializer):
        serializer.instance = save_label(self.request.user, Sector, serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = save_label(
            self.request.user,
            Sector,
            serializer.validated_data,
            serializer.instance.pk,
        )


class CategoryViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = CategorySerializer
    queryset = Category.objects.all()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_create(self, serializer):
        serializer.instance = save_category(self.request.user, serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = save_category(
            self.request.user,
            serializer.validated_data,
            serializer.instance.pk,
        )

    @extend_schema(request=None, responses=CategorySerializer)
    @action(detail=True, methods=["post"])
    def archive(self, request, **kwargs):
        return Response(
            self.get_serializer(archive_category(request.user, self.get_object().pk)).data
        )


class BrandViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = BrandSerializer
    queryset = Brand.objects.all()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_create(self, serializer):
        serializer.instance = save_label(self.request.user, Brand, serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = save_label(
            self.request.user,
            Brand,
            serializer.validated_data,
            serializer.instance.pk,
        )


class TagViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = TagSerializer
    queryset = Tag.objects.all()
    http_method_names = ["get", "post", "patch", "head", "options"]

    def perform_create(self, serializer):
        serializer.instance = save_label(self.request.user, Tag, serializer.validated_data)

    def perform_update(self, serializer):
        serializer.instance = save_label(
            self.request.user,
            Tag,
            serializer.validated_data,
            serializer.instance.pk,
        )


class SpecificationViewSet(
    mixins.ListModelMixin,
    mixins.RetrieveModelMixin,
    mixins.CreateModelMixin,
    viewsets.GenericViewSet,
):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = SpecificationSerializer
    queryset = SpecDefinition.objects.all()

    def perform_create(self, serializer):
        serializer.instance = save_specification(self.request.user, serializer.validated_data)


class ModelViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = StaffModelSerializer
    queryset = EquipmentModel.objects.prefetch_related(
        "tags",
        "aliases",
        "specifications",
        "accessories",
        Prefetch("images", queryset=ModelImage.objects.select_related("file__photo")),
    )
    http_method_names = ["get", "post", "patch", "put", "delete", "head", "options"]
    lookup_value_regex = r"[0-9]{1,19}"

    def get_serializer_class(self):
        if self.action in ("create", "partial_update"):
            return ModelWriteSerializer
        return super().get_serializer_class()

    @extend_schema(request=ModelWriteSerializer, responses={201: StaffModelSerializer})
    def create(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = save_equipment(request.user, serializer.validated_data)
        return Response(StaffModelSerializer(item).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=ModelWriteSerializer, responses=StaffModelSerializer)
    def partial_update(self, request, **kwargs):
        item = self.get_object()
        serializer = self.get_serializer(item, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        item = save_equipment(request.user, serializer.validated_data, item.pk)
        return Response(StaffModelSerializer(item).data)

    @extend_schema(request=ModelStatusSerializer, responses=StaffModelSerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, **kwargs):
        serializer = ModelStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = set_model_status(request.user, self.get_object().pk, **serializer.validated_data)
        return Response(self.get_serializer(item).data)

    @extend_schema(responses=PriceVersionSerializer(many=True))
    @action(detail=True, methods=["get"])
    def prices(self, request, **kwargs):
        page = self.paginate_queryset(self.get_object().prices.all())
        return self.get_paginated_response(PriceVersionSerializer(page, many=True).data)

    @extend_schema(request=PriceVersionSerializer, responses={201: PriceVersionSerializer})
    @prices.mapping.post
    def publish_price_version(self, request, **kwargs):
        serializer = PriceVersionSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        price = publish_price(request.user, self.get_object().pk, **serializer.validated_data)
        return Response(PriceVersionSerializer(price).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        parameters=[OpenApiParameter("position", int, OpenApiParameter.PATH)],
        request=ModelImageWriteSerializer,
        responses=StaffImageSerializer,
    )
    @action(detail=True, methods=["put"], url_path=r"images/(?P<position>[0-9]{1,2})")
    def image(self, request, position, **kwargs):
        serializer = ModelImageWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = link_model_image(
            request.user,
            self.get_object().pk,
            int(position),
            **serializer.validated_data,
        )
        return Response(StaffImageSerializer(item).data)

    @extend_schema(
        parameters=[OpenApiParameter("position", int, OpenApiParameter.PATH)], responses={204: None}
    )
    @image.mapping.delete
    def remove_image(self, request, position, **kwargs):
        unlink_model_image(request.user, self.get_object().pk, int(position))
        return Response(status=status.HTTP_204_NO_CONTENT)


class PackageViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, CanManageCatalog]
    serializer_class = StaffPackageSerializer
    queryset = Package.objects.select_related("current_version").prefetch_related(
        "current_version__components__model",
    )
    lookup_value_regex = r"[0-9]{1,19}"

    @extend_schema(request=PackageWriteSerializer, responses={201: StaffPackageSerializer})
    def create(self, request, **kwargs):
        serializer = PackageWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = save_package(request.user, serializer.validated_data)
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=PackageWriteSerializer, responses=StaffPackageSerializer)
    def update(self, request, **kwargs):
        serializer = PackageWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = save_package(request.user, serializer.validated_data, self.get_object().pk)
        return Response(self.get_serializer(item).data)

    @extend_schema(request=ModelStatusSerializer, responses=StaffPackageSerializer)
    @action(detail=True, methods=["post"], url_path="status")
    def set_status(self, request, **kwargs):
        serializer = ModelStatusSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = set_package_status(request.user, self.get_object().pk, **serializer.validated_data)
        return Response(self.get_serializer(item).data)
