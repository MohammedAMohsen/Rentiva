from django.shortcuts import get_object_or_404
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.accounts.access import has_grant, lock_access
from apps.accounts.models import User

from .models import Conversation


def visible_conversations(actor):
    queryset = Conversation.objects.all()
    if has_grant(actor, "support"):
        return queryset.filter(assigned_to=actor) | queryset.filter(owner=actor)
    return queryset.filter(owner=actor)


def lock_conversation(actor, identifier, *, internal=False, read_only=False):
    owner_id = get_object_or_404(Conversation, pk=identifier).owner_id
    access = lock_access(actor, owners=[owner_id], allow_closed_owners=True)
    conversation = get_object_or_404(Conversation.objects.select_for_update(), pk=identifier)
    staff = bool(
        access
        and "support" in access.grants
        and conversation.assigned_to_id == actor.pk
        and conversation.owner_id != actor.pk
    )
    if not staff and (internal or conversation.owner_id != actor.pk):
        raise NotFound()
    # Hide foreign resources before explaining why an authorized write is blocked.
    if not read_only and User.objects.filter(pk=owner_id, closed_at__isnull=False).exists():
        raise PermissionDenied("This customer account is closed.")
    return conversation, staff
