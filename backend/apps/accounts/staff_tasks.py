import logging
from smtplib import SMTPException

from celery import shared_task
from django.core.mail import EmailMultiAlternatives
from django.db import transaction
from django.utils import timezone
from kombu.exceptions import OperationalError

from .access import has_grant
from .models import StaffInvitation
from .staff_emails import invitation_message
from .staff_services import invitation_reference

logger = logging.getLogger(__name__)


@shared_task
def send_staff_invitation(invitation_id):
    with transaction.atomic():
        invitation = (
            StaffInvitation.objects.select_for_update()
            .select_related("created_by")
            .get(
                pk=invitation_id,
            )
        )
        if (
            invitation.delivery_state != "pending"
            or invitation.revoked_at
            or invitation.accepted_at
        ):
            return
        if invitation.expires_at <= timezone.now() or not has_grant(
            invitation.created_by,
            "team.manage",
        ):
            return
        invitation.delivery_state = "sending"
        invitation.save(update_fields=["delivery_state"])
    reference = invitation_reference(invitation)
    # Send outside the row lock. An unknown result is not permission to resend;
    # the manager can revoke this invitation and issue a fresh one after review.
    subject, body, html = invitation_message(invitation, reference)
    from django.conf import settings

    message = EmailMultiAlternatives(subject, body, settings.DEFAULT_FROM_EMAIL, [invitation.email])
    message.attach_alternative(html, "text/html")
    try:
        message.send(fail_silently=False)
    except (OSError, SMTPException):
        StaffInvitation.objects.filter(pk=invitation.pk).update(delivery_state="needs_review")
        logger.warning("Staff invitation %s needs delivery review.", invitation_id)
        return
    StaffInvitation.objects.filter(pk=invitation.pk).update(
        sent_at=timezone.now(),
        delivery_state="sent",
    )


def enqueue_invitation(invitation_id):
    try:
        send_staff_invitation.delay(invitation_id)
    except (OperationalError, OSError):
        logger.warning("Staff invitation %s remains unsent after broker failure.", invitation_id)


@shared_task
def resume_staff_invitations():
    for invitation_id in (
        StaffInvitation.objects.filter(
            delivery_state="pending",
            accepted_at__isnull=True,
            revoked_at__isnull=True,
            expires_at__gt=timezone.now(),
        )
        .values_list("pk", flat=True)
        .iterator()
    ):
        enqueue_invitation(invitation_id)
