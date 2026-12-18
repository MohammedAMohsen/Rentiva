import hmac
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from ipaddress import ip_address
from uuid import UUID, uuid4

from django.conf import settings
from django.core import signing
from django.utils import timezone
from rest_framework.exceptions import PermissionDenied

GUEST_SALT = "rentiva.assistant.guest.v1"
KEY_SALT = "rentiva.assistant.keys.v1"
# Leave one sweep interval of headroom beneath the 48-hour key-retention ceiling.
COOKIE_AGE = int(timedelta(hours=47).total_seconds())


@dataclass(frozen=True)
class Principal:
    kind: str
    key: str
    owner_id: int | None = None
    ip_key: str = ""
    cookie_value: str | None = None


def private_key(kind, value):
    secret = settings.SECRET_KEY.encode()
    return f"{kind}:" + hmac.new(secret, f"{KEY_SALT}:{kind}:{value}".encode(), sha256).hexdigest()


def client_address(request):
    try:
        peer = ip_address(request.META.get("REMOTE_ADDR", ""))
        trusted = {ip_address(value) for value in settings.ASSISTANT_TRUSTED_PROXIES}
        if peer in trusted:
            return str(ip_address(request.META.get("HTTP_X_REAL_IP", "")))
        return str(peer)
    except (ValueError, AttributeError):
        raise PermissionDenied("Assistant client identity is unavailable.") from None


def resolve_principal(request):
    if request.user.is_authenticated:
        return Principal("account", private_key("account", request.user.pk), request.user.pk)
    principal = resolve_guest_principal(request)
    if principal:
        return principal
    identifier = str(uuid4())
    cookie = signing.dumps(identifier, salt=GUEST_SALT)
    return guest_identity(request, identifier, cookie)


def resolve_guest_principal(request):
    cookie = request.COOKIES.get(settings.ASSISTANT_GUEST_COOKIE_NAME)
    try:
        identifier = str(UUID(signing.loads(cookie, salt=GUEST_SALT, max_age=COOKIE_AGE)))
    except (signing.BadSignature, TypeError, ValueError, AttributeError):
        return None
    return guest_identity(request, identifier, cookie)


def guest_identity(request, identifier, cookie):
    # Date-scoping prevents an IP digest becoming a durable visitor identifier.
    address = client_address(request)
    scope = f"{timezone.now().date()}:{address}"
    if settings.ASSISTANT_LOOPBACK_PREVIEW and ip_address(address).is_loopback:
        # In the local preview, every browser connects through the same loopback address.
        scope = f"{scope}:{identifier}"
    ip_key = private_key("ip", scope)
    return Principal("guest", private_key("guest", identifier), ip_key=ip_key, cookie_value=cookie)


def apply_guest_cookie(response, principal):
    if principal.kind == "guest" and principal.cookie_value:
        response.set_cookie(
            settings.ASSISTANT_GUEST_COOKIE_NAME,
            principal.cookie_value,
            max_age=COOKIE_AGE,
            httponly=True,
            secure=not settings.DEBUG,
            samesite="Strict",
            path="/api/v1/",
        )


def clear_guest_cookie(response):
    response.delete_cookie(settings.ASSISTANT_GUEST_COOKIE_NAME, path="/api/v1/", samesite="Strict")
