from django.db import transaction
from django.db.models import Min
from rest_framework.exceptions import NotFound, ValidationError

from .access import lock_conversation
from .models import Message, MessageCursor


def cursor_for(conversation, actor, boundary, internal):
    cursor, _ = MessageCursor.objects.get_or_create(
        conversation=conversation,
        viewer=actor,
        boundary=boundary,
        internal=internal,
        visibility_version=conversation.visibility_version,
    )
    return str(cursor.pk)


def message_rows(conversation, *, internal=False):
    return (
        Message.objects.filter(conversation=conversation, internal=internal)
        .annotate(shown_at=Min("receipts__shown_at"))
        .prefetch_related("attachments__file")
        .order_by("seq")
    )


@transaction.atomic
def read_messages(actor, identifier, *, after=None, before=None, internal=False):
    conversation, staff = lock_conversation(actor, identifier, internal=internal, read_only=True)
    if after and before:
        raise ValidationError("Choose after or before.")
    boundary = 0
    if after or before:
        cursors = MessageCursor.objects.filter(
            pk=after or before, conversation=conversation, viewer=actor, internal=internal
        )
        if staff:
            # Reassignment ends an agent's reading position, never the customer's own.
            cursors = cursors.filter(visibility_version=conversation.visibility_version)
        cursor = cursors.first()
        if cursor is None:
            raise NotFound()
        boundary = cursor.boundary
    rows = message_rows(conversation, internal=internal)
    if before:
        rows = rows.filter(seq__lt=boundary).order_by("-seq")
    else:
        rows = rows.filter(seq__gt=boundary)
    batch = list(rows[:11])
    more = len(batch) > 10
    batch = batch[:10]
    if before:
        batch.reverse()
    return {
        "results": batch,
        "after": cursor_for(conversation, actor, batch[-1].seq if batch else boundary, internal),
        "before": cursor_for(conversation, actor, batch[0].seq if batch else boundary, internal),
        "has_more": more,
    }
