from datetime import datetime, timedelta

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone, translation
from django.utils.crypto import salted_hmac

from apps.accounts.emails import (
    account_closed_message,
    activation_message,
    change_email_message,
    email_change_requested_message,
    password_changed_message,
    reset_password_message,
    subject_for,
)
from apps.accounts.models import User

from .branding import BrandedEmail
from .models import Event, Notification, SecurityMessage
from .services import create_delivery, wake_after_commit

CLOSURE_NOTICE_LIMIT = timedelta(days=7)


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
    security = SecurityMessage.objects.create(
        owner=user,
        kind=kind,
        recipient=old_email or (user.pending_email if kind == "change_email" else user.email),
        new_email=new_email,
        state_digest=security_digest(user, kind),
        token_timestamp=token_clock(timezone.now()),
    )
    event = Event.objects.create(kind=f"security.{kind}", resource_ref=security.pk)
    notice = Notification.objects.create(event=event, recipient=user)
    delivery = create_delivery(notice, due_at=timezone.now())
    if enqueue:
        wake_after_commit(delivery)
    return delivery


def token_clock(now):
    return int((now.replace(tzinfo=None) - datetime(2001, 1, 1)).total_seconds())


def record_closure(owner, email, language):
    """Tell the address the account had. Closure already removed it from the account."""
    security = SecurityMessage.objects.create(
        owner=owner,
        kind="account_closed",
        recipient=email,
        state_digest="",
        token_timestamp=token_clock(owner.closed_at),
    )
    event = Event.objects.create(kind="security.account_closed", resource_ref=security.pk)
    notice = Notification.objects.create(event=event, recipient=owner)
    # The profile no longer knows the language, so the delivery keeps it.
    wake_after_commit(create_delivery(notice, due_at=timezone.now(), language=language))


def closure_notice_waits(identifier, owner):
    security = SecurityMessage.objects.get(pk=identifier, owner=owner)
    return bool(owner.closed_at and security.recipient)


def forget_closed_address(identifier):
    """The address stays only as long as the message needs it."""
    SecurityMessage.objects.filter(pk=identifier).update(recipient="")


def forget_old_closed_addresses():
    """A message that never went out does not keep a closed account's address."""
    return (
        SecurityMessage.objects.filter(
            kind="account_closed", created_at__lte=timezone.now() - CLOSURE_NOTICE_LIMIT
        )
        .exclude(recipient="")
        .update(recipient="")
    )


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
    age = token_clock(now) - security.token_timestamp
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
        elif security.kind == "account_closed":
            text, html = account_closed_message(user)
        else:
            text, html = password_changed_message(user)
    message = BrandedEmail(
        subject, text, settings.DEFAULT_FROM_EMAIL, [security.recipient]
    )
    message.attach_alternative(html, "text/html")
    message.extra_headers["Message-ID"] = f"<{delivery.logical_key}@notifications.rentiva.invalid>"
    return message, language
