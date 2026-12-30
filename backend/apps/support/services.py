import hashlib
import json
from datetime import timedelta

from django.db import transaction
from django.db.models import Exists, OuterRef
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework.exceptions import NotFound, ValidationError

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent, User
from apps.files.models import FileObject
from apps.files.services import FileNotReady
from apps.notifications.models import Delivery, Event, Notification
from apps.rentals.booking import BookingConflict
from apps.rentals.models import Booking
from apps.wallet.models import TopUpRequest

from .access import lock_conversation
from .models import Assignment, Attachment, Conversation, Message, MessageReceipt, SupportPreference


def audit(actor, action, conversation, **changes):
    AuditEvent.objects.create(
        actor=actor, action=action, object_ref=str(conversation.pk), changes=changes
    )


@transaction.atomic
def create_conversation(actor, *, booking_id=None, topup_id=None):
    lock_access(actor)
    if booking_id and topup_id:
        raise ValidationError("Choose one context.")
    booking = topup = None
    if booking_id:
        booking = get_object_or_404(Booking, pk=booking_id, customer=actor)
    if topup_id:
        topup = get_object_or_404(TopUpRequest, public_id=topup_id, wallet__owner=actor)
    conversation = Conversation.objects.create(owner=actor, booking=booking, topup=topup)
    audit(actor, "support.created", conversation)
    return conversation


@transaction.atomic
def assign_conversation(actor, identifier, agent_id):
    owner_id = get_object_or_404(Conversation, pk=identifier).owner_id
    lock_access(
        actor,
        "support.assign",
        targets=[agent_id] if agent_id else (),
        owners=[owner_id],
        allow_closed_owners=True,
    )
    if agent_id is not None:
        agent = get_object_or_404(User, pk=agent_id)
        from apps.accounts.access import has_grant

        if not has_grant(agent, "support") or agent.closed_at:
            raise ValidationError({"agent_id": "Choose an active support agent."})
        if agent.pk == owner_id:
            raise ValidationError({"agent_id": "The customer cannot be the assigned agent."})
    conversation = get_object_or_404(Conversation.objects.select_for_update(), pk=identifier)
    if conversation.assigned_to_id == agent_id:
        return conversation
    Assignment.objects.filter(conversation=conversation, ended_at__isnull=True).update(
        ended_at=timezone.now()
    )
    assignment = Assignment.objects.create(
        conversation=conversation, agent_id=agent_id, changed_by=actor
    )
    conversation.assigned_to_id = agent_id
    conversation.visibility_version += 1
    # The customer sees updated_at, so work inside the team leaves it alone.
    conversation.save(update_fields=["assigned_to", "visibility_version"])
    audit(actor, "support.assigned", conversation, agent_id=agent_id)
    if Message.objects.filter(conversation=conversation, internal=False).exists():
        from apps.notifications.staff import notify_assigned

        notify_assigned(conversation, assignment)
    return conversation


def _message_digest(body, files, internal, important):
    values = [body, sorted(str(value) for value in files), internal, important]
    return hashlib.sha256(json.dumps(values, separators=(",", ":")).encode()).hexdigest()


def _lock_images(actor, files):
    images = list(
        FileObject.objects.select_for_update()
        .filter(
            public_id__in=files,
            owner=actor,
            purpose=FileObject.Purpose.SUPPORT_IMAGE,
        )
        .order_by("pk")
    )
    if len(images) != len(files):
        raise NotFound()
    if any(image.state != "ready" or image.expires_at <= timezone.now() for image in images):
        raise FileNotReady()
    if Attachment.objects.filter(file__in=images).exists():
        raise ValidationError({"files": "An image is already linked."})
    return images


def _announce_reply(conversation, message):
    from apps.notifications.services import create_delivery, wake_after_commit

    event = Event.objects.create(
        kind="support.reply", resource_ref=conversation.pk, occurrence_ref=message.pk
    )
    notice = Notification.objects.create(event=event, recipient_id=conversation.owner_id)
    delay = timedelta(0) if message.important else timedelta(minutes=15)
    wake_after_commit(create_delivery(notice, due_at=message.created_at + delay))


@transaction.atomic
def send_message(actor, identifier, key, body, *, files=(), internal=False, important=False):
    conversation, staff = lock_conversation(actor, identifier, internal=internal)
    if important and not staff:
        raise ValidationError({"important": "Only assigned support may mark a reply important."})
    if not key or len(key) > 100:
        raise ValidationError({"Idempotency-Key": "Provide a key of at most 100 characters."})
    if len(files) > 3 or len(set(files)) != len(files):
        raise ValidationError({"files": "Choose up to three different images."})
    digest = _message_digest(body, files, internal, important)
    existing = Message.objects.filter(
        conversation=conversation, sender=actor, client_key=key
    ).first()
    if existing:
        if existing.request_hash != digest:
            raise BookingConflict(
                "message_key_conflict", "This key already confirms another message."
            )
        return existing, False
    if conversation.state == Conversation.State.CLOSED:
        raise BookingConflict("conversation_closed", "Reopen this conversation before sending.")
    images = _lock_images(actor, files)
    message = Message.objects.create(
        conversation=conversation,
        seq=conversation.next_seq,
        sender=actor,
        from_staff=staff,
        internal=internal,
        important=important,
        body=body,
        client_key=key,
        request_hash=digest,
    )
    Attachment.objects.bulk_create([Attachment(file=image, message=message) for image in images])
    conversation.next_seq += 1
    changed = ["next_seq"]
    if not internal:
        conversation.state = Conversation.State.WAITING if staff else Conversation.State.OPEN
        changed += ["state", "updated_at"]
    conversation.save(update_fields=changed)
    if staff and not internal:
        _announce_reply(conversation, message)
    elif not staff:
        from apps.notifications.staff import notify_customer_message

        notify_customer_message(conversation, message)
    audit(
        actor,
        "support.note" if internal else "support.reply",
        conversation,
        message_id=str(message.pk),
    )
    return message, True


@transaction.atomic
def acknowledge_messages(actor, identifier, identifiers):
    conversation, staff = lock_conversation(actor, identifier)
    messages = list(
        Message.objects.filter(
            conversation=conversation,
            id__in=identifiers,
            internal=False,
            from_staff=not staff,
        )
    )
    if len(messages) != len(set(identifiers)):
        raise NotFound()
    for message in messages:
        MessageReceipt.objects.get_or_create(message=message, viewer=actor)
    return {"acknowledged": len(messages)}


@transaction.atomic
def change_state(actor, identifier, state):
    conversation, _ = lock_conversation(actor, identifier)
    if state != conversation.state:
        conversation.state = state
        conversation.closed_at = timezone.now() if state == Conversation.State.CLOSED else None
        conversation.reviewed_at = timezone.now()
        conversation.save(update_fields=["state", "closed_at", "reviewed_at", "updated_at"])
        audit(actor, "support.state", conversation, state=state)
    return conversation


@transaction.atomic
def update_preferences(actor, **choices):
    """Save the kinds of mail a person stops or allows. Other kinds cannot be stopped."""
    lock_access(actor)
    preference, _ = SupportPreference.objects.update_or_create(owner=actor, defaults=choices)
    AuditEvent.objects.create(
        actor=actor,
        action="support.preference",
        object_ref=str(actor.pk),
        changes=choices,
    )
    return preference


def update_preference(actor, enabled):
    return update_preferences(actor, email_enabled=enabled)


def eligible_support_deliveries(deliveries, *, now=None):
    displayed = MessageReceipt.objects.filter(
        message_id=OuterRef("pk"),
        viewer_id=OuterRef("conversation__owner_id"),
    )
    unseen = Message.objects.filter(
        pk=OuterRef("notification__event__occurrence_ref"),
        conversation__owner_id=OuterRef("notification__recipient_id"),
        internal=False,
        from_staff=True,
    ).filter(~Exists(displayed))
    return (
        deliveries.filter(
            notification__event__kind="support.reply",
            due_at__lte=now or timezone.now(),
            notification__recipient__is_active=True,
            notification__recipient__is_banned=False,
            notification__recipient__closed_at__isnull=True,
        )
        .exclude(notification__recipient__supportpreference__email_enabled=False)
        .exclude(state__in=["accepted", "suppressed"])
        .filter(Exists(unseen))
    )


def eligible_support_email(delivery, *, now=None):
    """Dispatch and grouping use the actual display receipt, never notice.read_at."""
    return eligible_support_deliveries(Delivery.objects.filter(pk=delivery.pk), now=now).exists()


def pending_support_email_groups(owner, *, now=None):
    deliveries = eligible_support_deliveries(
        Delivery.objects.filter(notification__recipient=owner, state="pending"),
        now=now,
    ).order_by("due_at", "pk")
    groups = {}
    for reference, identifier in deliveries.values_list("notification__event__resource_ref", "pk"):
        groups.setdefault(str(reference), []).append(identifier)
    return groups


@transaction.atomic
def set_preservation_hold(actor, identifier, enabled, reason):
    owner_id = get_object_or_404(Conversation, pk=identifier).owner_id
    lock_access(actor, "support.assign", owners=[owner_id], allow_closed_owners=True)
    conversation = get_object_or_404(Conversation.objects.select_for_update(), pk=identifier)
    if not reason.strip():
        raise ValidationError({"reason": "Document the preservation decision."})
    conversation.preservation_hold = enabled
    conversation.reviewed_at = timezone.now()
    conversation.save(update_fields=["preservation_hold", "reviewed_at"])
    # The protected audit stores the reason, never message content or transfer references.
    audit(actor, "support.preservation", conversation, enabled=enabled, reason=reason)
    return conversation
