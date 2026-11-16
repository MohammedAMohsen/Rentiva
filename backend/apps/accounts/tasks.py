"""Sending mail, off the request.

Queued rather than inline because an SMTP connection can take seconds or
hang, and the person who pressed "sign up" is waiting on it. A mail server
having a bad minute must not turn a successful signup into a 500.

The argument is always a primary key, never the user object: task arguments
sit serialised in Redis, so an object would ship a row that may be stale.
"""

import logging
from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.utils import timezone

from .models import User
from .staff_tasks import resume_staff_invitations, send_staff_invitation  # noqa: F401

logger = logging.getLogger(__name__)

def deliver_account_message(user_id, kind, **values):
    from apps.notifications.dispatch import dispatch_delivery
    from apps.notifications.security import record_security

    delivery = record_security(user_id, kind, enqueue=False, **values)
    if delivery:
        dispatch_delivery(delivery.pk)


@shared_task
def send_activation_email(user_id):
    deliver_account_message(user_id, "activation")


@shared_task
def send_reset_password_email(user_id):
    deliver_account_message(user_id, "reset_password")


@shared_task
def send_password_changed_email(user_id):
    deliver_account_message(user_id, "password_changed")


@shared_task
def send_email_change_notice(user_id, old_email, new_email):
    deliver_account_message(
        user_id, "email_change_requested", old_email=old_email, new_email=new_email,
    )


@shared_task
def send_change_email(user_id):
    deliver_account_message(user_id, "change_email")


@shared_task
def clear_stale_pending_emails():
    """Release addresses reserved by a request nobody ever confirmed.

    The link dies after PASSWORD_RESET_TIMEOUT, but that is not clearing the
    reservation: ChangeEmailSerializer refuses any address pending for
    anybody, so an abandoned request held it out of reach permanently.

    Run daily — see CELERY_BEAT_SCHEDULE.
    """
    cutoff = timezone.now() - timedelta(seconds=settings.PASSWORD_RESET_TIMEOUT)
    cleared = User.objects.filter(
        pending_email__isnull=False, pending_email_set_at__lt=cutoff
    ).update(pending_email=None, pending_email_set_at=None)
    if cleared:
        logger.info("Cleared %s stale pending email change(s).", cleared)
    return cleared


@shared_task
def flush_expired_tokens():
    """Delete refresh tokens that have already expired.

    With rotation and blacklisting every renewal writes two rows — roughly
    17,000 a year for an active user — and nothing was removing them. An
    expired token's signature no longer validates, so deleting it takes
    nothing away. SimpleJWT ships the command; this only schedules it.
    """
    from django.core.management import call_command

    call_command("flushexpiredtokens", verbosity=0)
    logger.info("Flushed expired refresh tokens.")
