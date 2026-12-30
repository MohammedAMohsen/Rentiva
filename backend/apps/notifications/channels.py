import logging
from dataclasses import dataclass
from smtplib import SMTPRecipientsRefused, SMTPResponseException

from django.conf import settings
from django.core.mail import get_connection

from .kinds import is_security, mail_switched_on

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ChannelResult:
    outcome: str
    reference: str = ""


def rejection(code):
    if 400 <= code < 500:
        return ChannelResult("temporary", f"smtp-rejected:{code}")
    if 500 <= code < 600:
        return ChannelResult("permanent", f"smtp-rejected:{code}")
    return ChannelResult("unknown")


def send_message(delivery, attempt, message):
    if settings.NOTIFICATION_FAKE_ROOT:
        from .local_provider import accept_message

        return accept_message(delivery, attempt, message)
    kind = delivery.notification.event.kind
    local_backend = settings.EMAIL_BACKEND in (
        "django.core.mail.backends.locmem.EmailBackend",
        "django.core.mail.backends.filebased.EmailBackend",
    )
    # Real mail needs the switch both when the event happened and now.
    allowed = is_security(kind) or (delivery.switched_on and mail_switched_on(kind))
    if not (allowed or local_backend):
        return ChannelResult("permanent", "channel-disabled")
    connection = get_connection(timeout=10)
    try:
        connection.open()
    except SMTPResponseException as error:
        # The server refused us, not this message. A corrected password lets it go out.
        return ChannelResult("temporary", f"smtp-not-opened:{error.smtp_code}")
    except OSError:
        return ChannelResult("temporary", "connection-not-opened")
    try:
        count = connection.send_messages([message])
    except SMTPRecipientsRefused as error:
        # These errors happen before a message can be accepted.
        codes = [value[0] for value in error.recipients.values()]
        return ChannelResult(
            "temporary" if all(400 <= code < 500 for code in codes) else "permanent",
            "envelope-rejected",
        )
    except SMTPResponseException as error:
        return rejection(error.smtp_code)
    finally:
        try:
            connection.close()
        except OSError:
            # Cleanup failure cannot erase a definitive acceptance/rejection response.
            logger.warning("The notification channel connection did not close cleanly.")
    return ChannelResult("accepted" if count == 1 else "unknown")


def match_attempt(delivery, attempt):
    if settings.NOTIFICATION_FAKE_ROOT:
        from .local_provider import match_acceptance

        return match_acceptance(delivery, attempt)
    return ChannelResult("unknown")
