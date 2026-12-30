"""The links and the words in every account email.

Separate from tasks.py so what a message says can change without touching
how it is sent. Every link points at the front end, never at the API: the
person lands on a page, and that page posts the uid and token.

The token needs no storage — it is a signed hash of the user's pk, password
hash, last_login and a timestamp, so it expires on its own
(PASSWORD_RESET_TIMEOUT) and dies the moment the password changes.

Each message goes out as text and HTML: clients that cannot render HTML, and
anything reading the mail aloud, need the text, and HTML alone reads as spam.
"""

from django.conf import settings
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from django.utils.translation import gettext, gettext_noop

from apps.notifications.branding import email_logo_url

from .tokens import activation_token, email_change_token

# `confirm_email` has its own generator so its tokens cannot be replayed
# against password reset — see tokens.py.
PAGE_TOKEN_GENERATORS = {
    "activate": activation_token,
    "confirm_email": email_change_token,
}


def build_user_token(user, page=None, *, timestamp=None):
    """The (uid, token) pair that identifies a user in a one-time link."""
    generator = PAGE_TOKEN_GENERATORS.get(page) or PasswordResetTokenGenerator()
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = (generator.make_token(user) if timestamp is None else
             generator._make_token_with_timestamp(user, timestamp, generator.secret))
    return uid, token


def build_link(user, page, *, token_timestamp=None):
    """A one-time link to a page on the front end.

    `page` is a key of settings.FRONTEND_PATHS — the same dict djoser reads,
    so each page has one definition rather than two that can drift apart.
    """
    uid, token = build_user_token(user, page, timestamp=token_timestamp)
    path = settings.FRONTEND_PATHS[page].format(uid=uid, token=token)
    return f"{settings.EMAIL_FRONTEND_PROTOCOL}://{settings.DOMAIN}/{path}"


def language_for(user):
    profile = getattr(user, "profile", None)
    preferred = getattr(profile, "preferred_language", "")
    return preferred or settings.LANGUAGE_CODE.split("-")[0]


SUBJECTS = {
    "activation": gettext_noop("Activate your account"),
    "reset_password": gettext_noop("Reset your password"),
    "password_changed": gettext_noop("Your password was changed"),
    "email_change_requested": gettext_noop("Someone asked to change your email address"),
    "change_email": gettext_noop("Confirm your new email address"),
    "account_closed": gettext_noop("Your account was closed"),
}


def subject_for(user, kind):
    with translation.override(language_for(user)):
        return gettext(SUBJECTS[kind])


def _render(user, template, *, body, button="", page=None, token_timestamp=None, **extra):
    locale = language_for(user)
    with translation.override(locale):
        link = build_link(user, page, token_timestamp=token_timestamp) if page else ""
        body = gettext(body).format(site=settings.SITE_NAME, **extra)
        button = gettext(button) if button else ""
        notice = gettext("This is an automatic account notice from {site}.").format(
            site=settings.SITE_NAME
        )
        fallback = gettext("If the button does not work, copy this address into your browser:")
        text = body + ("\n\n" + link if link else "") + "\n\n" + notice
        html = render_to_string(
            f"emails/{template}.html",
            {
                "site_name": settings.SITE_NAME,
                "logo_url": email_logo_url(),
                "title": gettext(SUBJECTS[template]),
                "link": link,
                "button": button,
                "body": body,
                "notice": notice,
                "fallback": fallback,
                "lang": locale,
                "dir": "rtl" if locale == "ar" else "ltr",
            },
        )
        return text, html


def activation_message(user, *, token_timestamp=None):
    return _render(
        user,
        "activation",
        page="activate",
        token_timestamp=token_timestamp,
        button=gettext_noop("Activate my account"),
        body=gettext_noop(
            "An account was created for this address on {site}. Open the link below to confirm it."
        ),
    )


def reset_password_message(user, *, token_timestamp=None):
    return _render(
        user,
        "reset_password",
        page="reset_password",
        token_timestamp=token_timestamp,
        button=gettext_noop("Set a new password"),
        body=gettext_noop(
            "A password reset was requested for your {site} account. "
            "Open the link below to choose a new one. "
            "If you did not request it, ignore this message."
        ),
    )


def password_changed_message(user):
    return _render(
        user,
        "password_changed",
        body=gettext_noop(
            "The password on your {site} account was just changed. "
            "If that was not you, reset it immediately "
            "and contact support."
        ),
    )


def email_change_requested_message(user, new_email):
    # Warning goes to the captured OLD address; never add an action link here.
    return _render(
        user,
        "email_change_requested",
        email=new_email,
        body=gettext_noop(
            "Someone asked to change the email address on your {site} "
            "account to {email}. If that was not you, change your "
            "password immediately and contact support."
        ),
    )


def change_email_message(user, *, token_timestamp=None):
    return _render(
        user,
        "change_email",
        page="confirm_email",
        token_timestamp=token_timestamp,
        button=gettext_noop("Confirm this address"),
        body=gettext_noop(
            "You asked to change the address on your {site} account "
            "to this one. Open the link below to confirm it. "
            "Your current address stays in use until confirmation."
        ),
    )


def account_closed_message(user):
    # Goes to the address the account had. It has no link: there is nothing left to open.
    return _render(
        user,
        "account_closed",
        body=gettext_noop(
            "Your {site} account was closed at your request. Your name, phone and email "
            "were removed from the account. Booking and payment records are kept, because the "
            "shop must keep its accounts. This is the last message from this account."
        ),
    )
