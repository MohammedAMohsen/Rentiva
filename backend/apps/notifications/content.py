import hashlib

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext, gettext_noop

from apps.accounts.emails import language_for

from .booking_receipts import render_booking_receipt
from .branding import BrandedEmail, email_logo_url
from .models import Reminder
from .reminders import reminder_schedule

LABELS = {
    "support.reply": gettext_noop("Unread support replies are available in your account."),
    "reminder.pickup": gettext_noop("Your equipment pickup window is approaching."),
    "reminder.return_24": gettext_noop("Your outstanding equipment is due for return tomorrow."),
    "reminder.return_2": gettext_noop("Your outstanding equipment is due for return soon."),
    "reminder.objection": gettext_noop(
        "Today is the saved last date to object to this settlement revision."
    ),
}


def resource_path(event):
    kind, resource, occurrence = event.kind, event.resource_ref, event.occurrence_ref
    if kind == "support.reply":
        return f"/api/v1/conversations/{resource}/messages/{occurrence}/"
    if kind.startswith("booking.") or kind in (
        "reminder.pickup",
        "reminder.return_24",
        "reminder.return_2",
    ):
        return f"/api/v1/bookings/{resource}/"
    if kind.startswith("topup."):
        return f"/api/v1/topups/{resource}/"
    if kind.startswith("settlement.") or kind == "reminder.objection":
        revision = (
            Reminder.objects.get(event=event).settlement_revision_id
            if kind == "reminder.objection"
            else occurrence
        )
        if kind == "settlement.published" or kind == "reminder.objection":
            return f"/api/v1/settlements/{resource}/revisions/{revision}/"
        return f"/api/v1/settlements/{resource}/"
    if kind == "refund.requested":
        return f"/api/v1/refunds/{resource}/"
    if kind.startswith("refund."):
        from apps.wallet.models import RefundPart
        request_id = RefundPart.objects.get(pk=resource).refund_id
        return f"/api/v1/refunds/{request_id}/"
    return "/api/v1/notifications/"


def render_message(delivery):
    user = delivery.notification.recipient
    event = delivery.notification.event
    language = delivery.language or language_for(user)
    language = language if language in ("ar", "en") else "ar"
    if event.kind.startswith("security."):
        from .security import render_security_message

        return render_security_message(delivery, language)
    with translation.override(language):
        if delivery.is_booking_receipt:
            subject, plain, html = render_booking_receipt(delivery, language)
        else:
            subject, plain, html = render_account_update(event, language)
    message = BrandedEmail(subject, plain, settings.DEFAULT_FROM_EMAIL, [user.email])
    message.attach_alternative(html, "text/html")
    message.extra_headers["Message-ID"] = f"<{delivery.logical_key}@notifications.rentiva.invalid>"
    return message, language


def render_account_update(event, language):
    body = gettext(LABELS.get(event.kind, "An update is available in your Rentiva account."))
    subject = gettext("Rentiva account update")
    schedule = ""
    if event.kind.startswith("reminder."):
        schedule = reminder_schedule(
            Reminder.objects.select_related(
                "revision__operating_version", "settlement_revision"
            ).get(event=event)
        )
    link = f"{settings.EMAIL_FRONTEND_PROTOCOL}://{settings.DOMAIN}{resource_path(event)}"
    context = {
        "site_name": settings.SITE_NAME,
        "body": body,
        "schedule": schedule,
        "link": link,
        "button": gettext("Open your account"),
        "notice": gettext("Sign in to view the authorized details."),
        "fallback": gettext(
            "If the button does not work, copy this address into your browser:"
        ),
        "lang": language,
        "dir": "rtl" if language == "ar" else "ltr",
        "logo_url": email_logo_url(),
        "title": subject,
    }
    return (
        subject,
        render_to_string("notifications/message.txt", context),
        render_to_string("notifications/message.html", context),
    )


def message_digest(message):
    content = [
        message.from_email,
        *message.to,
        message.subject,
        message.body,
        *(part.content for part in message.alternatives),
    ]
    return hashlib.sha256("\0".join(content).encode()).hexdigest()
