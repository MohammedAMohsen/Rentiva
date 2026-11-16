import logging
from dataclasses import dataclass
from smtplib import SMTPRecipientsRefused, SMTPResponseException

from django.conf import settings
from django.core.mail import get_connection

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
    # Only the approved local backends are enabled by this slice.
    security = delivery.notification.event.kind.startswith("security.")
    if not security and settings.EMAIL_BACKEND not in (
        "django.core.mail.backends.locmem.EmailBackend",
        "django.core.mail.backends.filebased.EmailBackend",
    ):
        return ChannelResult("permanent", "channel-disabled")
    connection = get_connection(timeout=10)
    try:
        connection.open()
    except SMTPResponseException as error:
        return rejection(error.smtp_code)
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
