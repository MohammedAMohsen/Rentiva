from django.db import transaction
from drf_spectacular.utils import PolymorphicProxySerializer, extend_schema
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.sessions import enforce_csrf

from .cart import cart_lines, cart_snapshot, find_cart, merge_cart, update_cart
from .cart_cookie import read_cart_cookie, set_cart_cookie
from .cart_serializers import (
    CartConflictSerializer,
    CartQuerySerializer,
    CartSerializer,
    CartWriteSerializer,
    MergeSerializer,
    QuoteConflictSerializer,
    QuoteCreateSerializer,
    QuoteSerializer,
)
from .quotes import create_quote, preview_cart, quote_reads


def cart_response(snapshot, cart, lines):
    snapshot["preview"] = preview_cart(cart, lines)
    return Response(CartSerializer(snapshot).data)


class CartView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    throttle_scope = "cart"
    serializer_class = CartSerializer

    @extend_schema(parameters=[CartQuerySerializer])
    def get(self, request, **kwargs):
        query = CartQuerySerializer(data=request.query_params)
        query.is_valid(raise_exception=True)
        with transaction.atomic():
            cart = find_cart(request.user, read_cart_cookie(request))
            lines = cart_lines(cart) if cart else []
            snapshot = cart_snapshot(cart, lines, **query.validated_data)
        return cart_response(snapshot, cart, lines)

    @extend_schema(
        request=CartWriteSerializer, responses={200: CartSerializer, 409: CartConflictSerializer}
    )
    def patch(self, request, **kwargs):
        if not request.user.is_authenticated:
            enforce_csrf(request)
        serializer = CartWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        snapshot, cart, lines, token = update_cart(
            request.user, read_cart_cookie(request), **serializer.validated_data
        )
        response = cart_response(snapshot, cart, lines)
        if token:
            set_cart_cookie(response, token)
        return response


class CartMergeView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "cart"
    serializer_class = MergeSerializer

    @extend_schema(responses={200: CartSerializer, 409: CartConflictSerializer})
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return cart_response(*merge_cart(request.user, **serializer.validated_data))


class QuoteCreateView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    throttle_scope = "quote"
    serializer_class = QuoteCreateSerializer

    @extend_schema(
        responses={
            200: QuoteSerializer,
            201: QuoteSerializer,
            409: PolymorphicProxySerializer(
                component_name="QuoteCreateConflict",
                serializers=[CartConflictSerializer, QuoteConflictSerializer],
                resource_type_field_name=None,
            ),
        }
    )
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        quote, created = create_quote(request.user, **serializer.validated_data)
        return Response(
            QuoteSerializer(quote).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )


class QuoteDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = QuoteSerializer
    lookup_field = "public_id"
    lookup_url_kwarg = "quote_id"

    def get_queryset(self):
        return quote_reads(self.request.user)
