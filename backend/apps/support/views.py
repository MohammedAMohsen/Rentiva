from django.db import transaction
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics
from rest_framework.exceptions import PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response

from apps.accounts.access import has_grant, lock_access
from apps.files.serializers import CatalogPreviewSerializer

from .access import visible_conversations
from .attachments import attachment_descriptor, download_attachment
from .hours import support_hours
from .models import Conversation, SupportPreference
from .reads import message_rows, read_messages
from .serializers import (
    ConversationCreateSerializer,
    ConversationSerializer,
    CursorQuerySerializer,
    HoursSerializer,
    MessagePageSerializer,
    MessageSerializer,
    PreferenceSerializer,
    PreservationSerializer,
    QueueSerializer,
    ReceiptResultSerializer,
    ReceiptSerializer,
    SendMessageSerializer,
    StateSerializer,
    SupportAssignmentSerializer,
)
from .services import (
    acknowledge_messages,
    assign_conversation,
    change_state,
    create_conversation,
    send_message,
    set_preservation_hold,
    update_preference,
)


class ConversationListView(generics.ListCreateAPIView):
    permission_classes = [IsAuthenticated]
    queryset = Conversation.objects.none()
    throttle_scope = "cart"

    def get_throttles(self):
        self.throttle_scope = "cart" if self.request.method == "POST" else None
        return super().get_throttles()

    def get_serializer_class(self):
        return (
            ConversationCreateSerializer
            if self.request.method == "POST"
            else ConversationSerializer
        )

    def get_queryset(self):
        return (
            visible_conversations(self.request.user)
            .select_related("topup", "booking")
            .order_by("-updated_at", "id")
        )

    @extend_schema(responses={201: ConversationSerializer})
    def post(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation = create_conversation(request.user, **serializer.validated_data)
        return Response(ConversationSerializer(conversation).data, status=201)


class ConversationDetailView(generics.RetrieveAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ConversationSerializer
    lookup_url_kwarg = "conversation_id"

    def get_queryset(self):
        return visible_conversations(self.request.user).select_related("topup", "booking")


class QueueView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = QueueSerializer
    queryset = Conversation.objects.none()

    def get_queryset(self):
        if not has_grant(self.request.user, "support.assign"):
            raise PermissionDenied("This action requires support assignment permission.")
        return Conversation.objects.all().order_by("created_at", "id")


class AssignmentView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SupportAssignmentSerializer
    throttle_scope = "cart"

    @extend_schema(responses=QueueSerializer)
    def post(self, request, conversation_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        conversation = assign_conversation(
            request.user, conversation_id, **serializer.validated_data
        )
        return Response(QueueSerializer(conversation).data)


class MessageView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = SendMessageSerializer
    internal = False
    throttle_scope = "cart"

    def get_throttles(self):
        self.throttle_scope = "cart" if self.request.method == "POST" else None
        return super().get_throttles()

    @extend_schema(parameters=[CursorQuerySerializer], responses=MessagePageSerializer)
    def get(self, request, conversation_id, **kwargs):
        serializer = CursorQuerySerializer(data=request.query_params)
        serializer.is_valid(raise_exception=True)
        page = read_messages(
            request.user, conversation_id, internal=self.internal, **serializer.validated_data
        )
        return Response(MessagePageSerializer(page).data)

    @extend_schema(
        parameters=[
            OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)
        ],
        responses={200: MessageSerializer, 201: MessageSerializer},
    )
    @transaction.atomic
    def post(self, request, conversation_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        message, created = send_message(
            request.user,
            conversation_id,
            request.headers.get("Idempotency-Key", ""),
            internal=self.internal,
            **serializer.validated_data,
        )
        row = message_rows(message.conversation, internal=self.internal).get(pk=message.pk)
        return Response(MessageSerializer(row).data, status=201 if created else 200)


class NoteView(MessageView):
    internal = True


class ReceiptView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = ReceiptSerializer
    throttle_scope = "cart"

    @extend_schema(responses=ReceiptResultSerializer)
    def post(self, request, conversation_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        result = acknowledge_messages(
            request.user, conversation_id, serializer.validated_data["messages"]
        )
        return Response(result)


class StateView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = StateSerializer
    throttle_scope = "cart"

    @extend_schema(responses=ConversationSerializer)
    def post(self, request, conversation_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            ConversationSerializer(
                change_state(request.user, conversation_id, serializer.validated_data["state"])
            ).data
        )


class SupportHoursView(generics.GenericAPIView):
    permission_classes = [AllowAny]
    serializer_class = HoursSerializer

    def get(self, request, **kwargs):
        return Response(support_hours())


class PreferenceView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PreferenceSerializer

    @transaction.atomic
    def get(self, request, **kwargs):
        lock_access(request.user)
        preference, _ = SupportPreference.objects.get_or_create(owner=request.user)
        return Response(PreferenceSerializer(preference).data)

    def put(self, request, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        preference = update_preference(request.user, serializer.validated_data["email_enabled"])
        return Response(PreferenceSerializer(preference).data)


class AttachmentView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CatalogPreviewSerializer

    def get(self, request, file_id, **kwargs):
        return Response(attachment_descriptor(request.user, file_id, request.version))


class AttachmentDownloadView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = CatalogPreviewSerializer

    @extend_schema(
        parameters=[
            OpenApiParameter("X-File-Reference", str, OpenApiParameter.HEADER, required=True)
        ],
        responses={(200, "image/png"): bytes},
    )
    def get(self, request, file_id, **kwargs):
        return download_attachment(
            request.user, file_id, request.headers.get("X-File-Reference", "")
        )


class PreservationView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = PreservationSerializer
    throttle_scope = "cart"

    @extend_schema(responses=ConversationSerializer)
    def post(self, request, conversation_id, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        return Response(
            ConversationSerializer(
                set_preservation_hold(request.user, conversation_id, **serializer.validated_data)
            ).data
        )


class MessageDetailView(generics.GenericAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = MessageSerializer

    @extend_schema(operation_id="support_message_retrieve")
    @transaction.atomic
    def get(self, request, conversation_id, message_id, **kwargs):
        from django.shortcuts import get_object_or_404

        from .access import lock_conversation

        conversation, _ = lock_conversation(request.user, conversation_id, read_only=True)
        message = get_object_or_404(message_rows(conversation), pk=message_id)
        return Response(MessageSerializer(message).data)
