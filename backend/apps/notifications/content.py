import hashlib

from django.conf import settings
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import gettext

from apps.accounts.emails import language_for

from .booking_receipts import render_booking_receipt
from .branding import BrandedEmail, email_logo_url
from .documents import customer_document, unit_group_document
from .grouping import grouped_events
from .kinds import BOOKING_RECEIPTS, STAFF_DIGEST, UNIT_EVENTS, is_security
from .links import STAFF, page_path, site_url
from .models import Receipt
from .staff_documents import digest_document, staff_document


def event_document(event):
    """The document of one event, in the active language. The bell uses it too."""
    if event.kind.startswith("staff."):
        return staff_document(event)
    return customer_document(event)


def delivery_document(delivery):
    """The document to mail and its page. A grouped message speaks for its whole group."""
    event = delivery.notification.event
    if event.kind in STAFF_DIGEST:
        return digest_document(grouped_events(delivery)), STAFF
    if event.kind in UNIT_EVENTS and event.facts:
        return unit_group_document(grouped_events(delivery)), page_path(event)
    return event_document(event), page_path(event)


def render_message(delivery):
    user = delivery.notification.recipient
    event = delivery.notification.event
    language = delivery.language or language_for(user)
    language = language if language in ("ar", "en") else "ar"
    if is_security(event.kind):
        from .security import render_security_message

        return render_security_message(delivery, language)
    with translation.override(language):
        if event.kind in BOOKING_RECEIPTS:
            subject, plain, html = render_booking_receipt(delivery, language)
        else:
            subject, plain, html = render_document(delivery, language)
    message = BrandedEmail(subject, plain, settings.DEFAULT_FROM_EMAIL, [user.email])
    message.attach_alternative(html, "text/html")
    message.extra_headers["Message-ID"] = f"<{delivery.logical_key}@notifications.rentiva.invalid>"
    return message, language


def render_document(delivery, language):
    document, path = delivery_document(delivery)
    receipt = Receipt.objects.filter(event=delivery.notification.event_id).first()
    staff = delivery.notification.event.kind.startswith("staff.")
    arabic = language == "ar"
    context = {
        "site_name": settings.SITE_NAME,
        "logo_url": email_logo_url(),
        "lang": language,
        "dir": "rtl" if arabic else "ltr",
        "align": "right" if arabic else "left",
        "opposite_align": "left" if arabic else "right",
        "title": document.title,
        "document": document,
        "items": [
            {**item, "link": site_url(item["path"]) if item.get("path") else ""}
            for item in document.items
        ],
        "receipt_number": receipt.number if receipt else "",
        "link": site_url(path),
        "button": document.button
        or (gettext("Open the staff pages") if staff else gettext("Open your account")),
        "notice": gettext("Sign in to view the authorized details."),
        "fallback": gettext("If the button does not work, copy this address into your browser:"),
    }
    return (
        f"{document.title} | {settings.SITE_NAME}",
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
