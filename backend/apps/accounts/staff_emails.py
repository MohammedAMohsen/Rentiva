from django.conf import settings
from django.template.loader import render_to_string
from django.utils import translation

from apps.notifications.branding import email_logo_url

from .emails import language_for
from .models import User


def invitation_message(invitation, reference):
    recipient = (
        User.objects.filter(email__iexact=invitation.email).select_related("profile").first()
    )
    locale = language_for(recipient) if recipient else settings.LANGUAGE_CODE.split("-")[0]
    link = f"{settings.EMAIL_FRONTEND_PROTOCOL}://{settings.DOMAIN}/staff/invitation"
    with translation.override(locale):
        subject = translation.gettext("Rentiva staff invitation")
        body = translation.gettext("Sign in with the invited email, then accept this invitation.")
        context = {
            "site_name": settings.SITE_NAME,
            "logo_url": email_logo_url(),
            "title": subject,
            "body": body,
            "reference": reference,
            "invitation_link": link,
            "lang": locale,
            "dir": "rtl" if locale == "ar" else "ltr",
            "notice": translation.gettext(
                "This is an automatic account notice from {site}."
            ).format(
                site=settings.SITE_NAME,
            ),
        }
        return (
            subject,
            f"{body}\n{link}\n{reference}",
            render_to_string(
                "emails/staff_invitation.html",
                context,
            ),
        )
