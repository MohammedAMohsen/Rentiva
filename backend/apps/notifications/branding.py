from email import policy
from functools import lru_cache
from pathlib import Path

from django.conf import settings
from django.core.mail import EmailMultiAlternatives

LOGO_PATH = Path(__file__).parent / "static" / "brand" / "rentiva-email-wordmark.png"
LOGO_ID = "rentiva-email-wordmark@notifications.rentiva.invalid"


def email_logo_url():
    default_url = f"https://{settings.DOMAIN}/static/brand/rentiva-logo-light.png"
    if settings.NOTIFICATION_LOGO_URL == default_url:
        return f"cid:{LOGO_ID}"
    return settings.NOTIFICATION_LOGO_URL


@lru_cache(maxsize=1)
def logo_bytes():
    return LOGO_PATH.read_bytes()


class BrandedEmail(EmailMultiAlternatives):
    def message(self, *, policy=policy.default):
        message = super().message(policy=policy)
        html = message.get_body(preferencelist=("html",))
        if html is not None and f"cid:{LOGO_ID}" in html.get_content():
            html.add_related(
                logo_bytes(), maintype="image", subtype="png", cid=f"<{LOGO_ID}>",
                filename=LOGO_PATH.name, disposition="inline",
            )
        return message
