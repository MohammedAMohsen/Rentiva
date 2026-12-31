from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from apps.accounts.permissions import CanOperate

from .models import Unit
from .serializers import (
    BlockSerializer,
    BlockWriteSerializer,
    RepairSerializer,
    RepairWriteSerializer,
    UnitCreateSerializer,
    UnitSerializer,
    UnitUpdateSerializer,
)
from .services import cancel_block, create_block, create_unit, record_repair, update_unit


class UnitViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, viewsets.GenericViewSet):
    permission_classes = [IsAuthenticated, CanOperate]
    serializer_class = UnitSerializer
    queryset = Unit.objects.all()
    lookup_value_regex = r"[0-9]{1,19}"

    @extend_schema(request=UnitCreateSerializer, responses={201: UnitSerializer})
    def create(self, request, **kwargs):
        serializer = UnitCreateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = create_unit(request.user, serializer.validated_data)
        return Response(self.get_serializer(item).data, status=status.HTTP_201_CREATED)

    @extend_schema(request=UnitUpdateSerializer, responses=UnitSerializer)
    def partial_update(self, request, **kwargs):
        serializer = UnitUpdateSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        item = update_unit(request.user, self.get_object().pk, serializer.validated_data)
        return Response(self.get_serializer(item).data)

    @extend_schema(responses=RepairSerializer(many=True))
    @action(detail=True, methods=["get"])
    def repairs(self, request, **kwargs):
        page = self.paginate_queryset(self.get_object().repairs.select_related("actor"))
        return self.get_paginated_response(RepairSerializer(page, many=True).data)

    @extend_schema(
        request=RepairWriteSerializer,
        responses={201: UnitSerializer},
        description=(
            "Return a unit in maintenance to service. The return inspection, the deposit "
            "and any claim do not change. 409 codes: unit_out, inspection_required, "
            "unit_not_in_maintenance."
        ),
    )
    @repairs.mapping.post
    def add_repair(self, request, **kwargs):
        serializer = RepairWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        unit = record_repair(request.user, self.get_object().pk, **serializer.validated_data)
        return Response(self.get_serializer(unit).data, status=status.HTTP_201_CREATED)

    @extend_schema(responses=BlockSerializer(many=True))
    @action(detail=True, methods=["get"])
    def blocks(self, request, **kwargs):
        page = self.paginate_queryset(self.get_object().blocks.all())
        return self.get_paginated_response(BlockSerializer(page, many=True).data)

    @extend_schema(request=BlockWriteSerializer, responses={201: BlockSerializer})
    @blocks.mapping.post
    def add_block(self, request, **kwargs):
        serializer = BlockWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        block = create_block(request.user, self.get_object().pk, **serializer.validated_data)
        block.refresh_from_db()
        return Response(BlockSerializer(block).data, status=status.HTTP_201_CREATED)

    @extend_schema(
        parameters=[OpenApiParameter("block_id", int, OpenApiParameter.PATH)],
        request=None,
        responses=BlockSerializer,
    )
    @action(detail=True, methods=["post"], url_path=r"blocks/(?P<block_id>[0-9]{1,19})/cancel")
    def cancel(self, request, block_id, **kwargs):
        block = cancel_block(request.user, self.get_object().pk, block_id)
        return Response(BlockSerializer(block).data)
