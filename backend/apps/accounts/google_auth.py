"""Sign in with Google.

The browser gets an ID token from Google and posts it here. verify_oauth2_token
fetches Google's public keys and checks the signature, expiry, issuer and that
`aud` is our client ID — without that last check anyone could sign in with a
token their own Google app issued. email_verified is the second gate.
"""

from django.conf import settings
from django.db import IntegrityError, transaction
from google.auth.exceptions import GoogleAuthError, TransportError
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token
from rest_framework import serializers
from rest_framework.exceptions import APIException

from .models import User
from .services import create_user_with_unique_username

# google-auth defaults this network call to 120 seconds — two minutes of a
# gunicorn worker held on one sign-in.
GOOGLE_CERTS_TIMEOUT = 10


class GoogleVerificationUnavailable(APIException):
    status_code = 503
    default_detail = "Google sign-in is temporarily unavailable."
    default_code = "google_verification_unavailable"


class _TimeoutRequest(google_requests.Request):
    """google-auth's transport, with our timeout instead of its default."""

    def __call__(self, url, method="GET", body=None, headers=None,
                 timeout=GOOGLE_CERTS_TIMEOUT, **kwargs):
        return super().__call__(url, method, body, headers, timeout=timeout, **kwargs)


def verify_google_token(token):
    if not settings.GOOGLE_CLIENT_ID:
        raise serializers.ValidationError("Google sign-in is not configured on this server.")
    try:
        payload = id_token.verify_oauth2_token(
            token,
            _TimeoutRequest(),
            settings.GOOGLE_CLIENT_ID,
        )
    except TransportError:
        raise GoogleVerificationUnavailable() from None
    except (ValueError, GoogleAuthError):
        # Use the same response for malformed tokens, bad signatures and rejected claims.
        raise serializers.ValidationError("Invalid or expired Google token.") from None

    if payload.get("email_verified") is not True or not payload.get("email"):
        raise serializers.ValidationError("This Google email is not verified.")

    # A third-party address can change owners after Google first verifies it.
    # Only Gmail and Google Workspace establish current control of the address.
    if not payload["email"].lower().endswith("@gmail.com") and not payload.get("hd"):
        raise serializers.ValidationError({
            "code": "google_email_not_authoritative",
            "detail": "Use email sign-in to prove current control of this address.",
        })
    return payload


def create_google_user(email, payload):
    """A new account for an address Google has already verified.

    is_active=True with no activation mail: that mail checks only that the
    person controls the address. set_unusable_password() means no password at
    all, not a blank one; the owner can add one through set-new-password, and
    has_usable_password on /auth/users/me/ tells the interface to offer that.
    """
    # One transaction: a failure between the insert and the password write
    # leaves a password of '', which Django reads as *usable* — so the owner
    # is refused set-new-password and can never set one.
    with transaction.atomic():
        user = create_user_with_unique_username(
            email,
            first_name=payload.get("given_name", ""),
            last_name=payload.get("family_name", ""),
            is_active=True,
        )
        user.set_unusable_password()
        user.save(update_fields=["password"])
    return user


def get_or_create_user_from_google(payload):
    """An existing account signs in; a new address becomes an account."""
    # Google can return mixed case; without this the same person would get a
    # second, duplicate account.
    email = payload["email"].lower()
    if not User.objects.filter(email=email).exists():
        try:
            return create_google_user(email, payload)
        except IntegrityError:
            # A parallel sign-in created it first; continue with that account.
            pass
    with transaction.atomic():
        # Locked, so a ban saved meanwhile is not overwritten by activation.
        user = User.objects.select_for_update(no_key=True).get(email=email)
        activate_unused_account(user)
    return user


def activate_unused_account(user):
    """Activate a signup whose owner never opened the activation mail.

    `last_login is None` narrows this to an account never used; one signed
    into before was switched off deliberately.
    """
    if user.is_active or user.is_banned or user.closed_at or user.last_login is not None:
        return
    # The password goes, and this is the part that matters: an attacker can
    # register with somebody else's address and their own password, and the
    # account sits inactive because the mail went to the victim. Keeping that
    # password would hand the attacker a working key the moment the victim
    # signed in with Google.
    user.is_active = True
    user.set_unusable_password()
    user.save(update_fields=["is_active", "password"])
