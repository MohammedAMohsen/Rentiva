from datetime import timedelta

from django.conf import settings
from django.core import signing
from django.db import transaction
from django.shortcuts import get_object_or_404
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import NotFound

from apps.files.models import FileObject
from apps.files.services import verified_image_response

from .access import lock_conversation
from .models import Attachment

ATTACHMENT_SALT = "rentiva.support-attachment"


def read_attachment(actor, identifier):
    attachment = get_object_or_404(
        Attachment.objects.select_related("message"), file__public_id=identifier
    )
    lock_conversation(
        actor,
        attachment.message.conversation_id,
        internal=attachment.message.internal,
        read_only=True,
    )
    return get_object_or_404(
        FileObject.objects.select_for_update(), pk=attachment.file_id, state="ready"
    )


@transaction.atomic
def attachment_descriptor(actor, identifier, version):
    item = read_attachment(actor, identifier)
    return {
        "url": reverse(
            "support-attachment-download", kwargs={"version": version, "file_id": identifier}
        ),
        "download_reference": signing.dumps(
            {"file": str(item.public_id), "actor": actor.pk}, salt=ATTACHMENT_SALT
        ),
        "expires_at": timezone.now() + timedelta(seconds=settings.PRIVATE_DOWNLOAD_SECONDS),
    }


@transaction.atomic
def download_attachment(actor, identifier, reference):
    try:
        payload = signing.loads(
            reference, salt=ATTACHMENT_SALT, max_age=settings.PRIVATE_DOWNLOAD_SECONDS
        )
    except signing.BadSignature:
        raise NotFound() from None
    if payload != {"file": str(identifier), "actor": actor.pk}:
        raise NotFound()
    response = verified_image_response(
        read_attachment(actor, identifier), filename="support-image.png"
    )
    response["Cache-Control"] = "private, no-store"
    return response
