import re

from django.conf import settings

COOKIE_PATH = "/api/v1/"


def read_cart_cookie(request):
    token = request.COOKIES.get(settings.GUEST_CART_COOKIE_NAME, "")
    return token if re.fullmatch(r"[A-Za-z0-9_-]{43}", token) else ""


def set_cart_cookie(response, token):
    response.set_cookie(
        settings.GUEST_CART_COOKIE_NAME,
        token,
        max_age=settings.GUEST_CART_SECONDS,
        secure=not settings.DEBUG,
        httponly=True,
        samesite="Lax",
        path=COOKIE_PATH,
    )


def clear_cart_cookie(response):
    response.delete_cookie(settings.GUEST_CART_COOKIE_NAME, path=COOKIE_PATH, samesite="Lax")
    response.cookies[settings.GUEST_CART_COOKIE_NAME]["httponly"] = True
    response.cookies[settings.GUEST_CART_COOKIE_NAME]["secure"] = not settings.DEBUG
