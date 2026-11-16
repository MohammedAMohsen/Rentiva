from datetime import datetime

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.db import connection, transaction
from django.utils import timezone, translation
from django.utils.crypto import salted_hmac

from apps.accounts.emails import (
    activation_message,
    change_email_message,
    email_change_requested_message,
    password_changed_message,
    reset_password_message,
    subject_for,
)
from apps.accounts.models import User

from .models import Delivery, Event, Notification, SecurityMessage


def security_digest(user, kind):
    value = f"{user.pk}:{user.password}:{user.email}:{user.last_login}"
    if kind == "change_email":
        value += f":{user.pending_email}:{user.pending_email_set_at}"
    return salted_hmac("notifications.security", value, algorithm="sha256").hexdigest()


@transaction.atomic
def record_security(user_id, kind, *, old_email=None, new_email="", enqueue=True):
    # Closure must either minimize this snapshot after commit or win before it is read.
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM accounts_user WHERE id = %s FOR SHARE", [user_id])
    user = User.objects.get(pk=user_id)
    if user.closed_at or user.is_banned:
        return
    if kind == "change_email" and not user.pending_email:
        return
    timestamp = int((timezone.now().replace(tzinfo=None) - datetime(2001, 1, 1)).total_seconds())
    security = SecurityMessage.objects.create(
        owner=user,
        kind=kind,
        recipient=old_email or (user.pending_email if kind == "change_email" else user.email),
        new_email=new_email,
        state_digest=security_digest(user, kind),
        token_timestamp=timestamp,
    )
    event = Event.objects.create(kind=f"security.{kind}", resource_ref=security.pk)
    notice = Notification.objects.create(event=event, recipient=user)
    delivery = Delivery.objects.create(notification=notice, channel="email", due_at=timezone.now())
    if enqueue:
        from .dispatch import wake_delivery

        transaction.on_commit(lambda: wake_delivery(delivery.pk))
    return delivery


def security_is_current(identifier, owner, now):
    security = SecurityMessage.objects.get(pk=identifier, owner=owner)
    if security.kind in ("email_change_requested", "password_changed"):
        return True
    if security.state_digest != security_digest(owner, security.kind):
        return False
    if security.kind == "activation" and owner.is_active:
        return False
    if security.kind == "change_email" and security.recipient != owner.pending_email:
        return False
    age = (
        int((now.replace(tzinfo=None) - datetime(2001, 1, 1)).total_seconds())
        - security.token_timestamp
    )
    return 0 <= age <= settings.PASSWORD_RESET_TIMEOUT


def render_security_message(delivery, language):
    user = delivery.notification.recipient
    security = SecurityMessage.objects.get(pk=delivery.notification.event.resource_ref)
    # This snapshot chooses the current language once; retries keep exactly these bytes.
    profile = getattr(user, "profile", None)
    if profile is not None:
        profile.preferred_language = language
    with translation.override(language):
        subject = subject_for(user, security.kind)
        if security.kind == "activation":
            text, html = activation_message(user, token_timestamp=security.token_timestamp)
        elif security.kind == "reset_password":
            text, html = reset_password_message(user, token_timestamp=security.token_timestamp)
        elif security.kind == "change_email":
            text, html = change_email_message(user, token_timestamp=security.token_timestamp)
        elif security.kind == "email_change_requested":
            text, html = email_change_requested_message(user, security.new_email)
        else:
            text, html = password_changed_message(user)
    message = EmailMultiAlternatives(
        subject, text, settings.DEFAULT_FROM_EMAIL, [security.recipient]
    )
    message.attach_alternative(html, "text/html")
    message.extra_headers["Message-ID"] = f"<{delivery.logical_key}@notifications.rentiva.invalid>"
    return message, language
