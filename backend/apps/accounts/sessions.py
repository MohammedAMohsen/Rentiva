"""Browser token transport; JWT validation/revocation stays with SimpleJWT."""

from django.conf import settings
from django.middleware.csrf import rotate_token
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import APIException, ValidationError


class CsrfRejected(APIException):
    status_code = 403
    default_detail = "CSRF verification failed."
    default_code = "csrf_failed"


def enforce_csrf(request):
    # APIViews are csrf_exempt: middleware alone does not protect this flow.
    check = CSRFCheck(lambda request: None)
    check.process_request(request._request)
    if check.process_view(request._request, lambda request: None, (), {}):
        raise CsrfRejected()


def read_refresh_cookie(request):
    if request.data:
        raise ValidationError({"detail": "Send the refresh cookie, not a JSON token."})
    return request.COOKIES.get(settings.REFRESH_COOKIE_NAME, "")


def set_refresh_cookie(response, token):
    response.set_cookie(
        settings.REFRESH_COOKIE_NAME, token,
        max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        secure=not settings.DEBUG, httponly=True, samesite="Lax", path="/api/v1/auth/",
    )


def clear_refresh_cookie(response):
    response.delete_cookie(settings.REFRESH_COOKIE_NAME, path="/api/v1/auth/", samesite="Lax")
    response.cookies[settings.REFRESH_COOKIE_NAME]["httponly"] = True
    response.cookies[settings.REFRESH_COOKIE_NAME]["secure"] = not settings.DEBUG


def clear_guest_assistant(request, response):
    """Forget the visitor's assistant data when the account behind a browser changes."""
    from apps.assistant.identity import clear_guest_cookie, resolve_guest_principal
    from apps.assistant.retention import clear_guest

    guest = resolve_guest_principal(request)
    if guest:
        clear_guest(guest)
    clear_guest_cookie(response)


class CsrfProtectedSessionMixin:
    rotate_login_csrf = True

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        enforce_csrf(request)

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == 200 and isinstance(response.data, dict):
            token = response.data.pop("refresh", None)
            if token:
                set_refresh_cookie(response, token)
                if self.rotate_login_csrf:
                    clear_guest_assistant(request, response)
                    rotate_token(request._request)
        response["Cache-Control"] = "no-store"
        return response
