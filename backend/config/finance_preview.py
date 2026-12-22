"""Settings for the synthetic, loopback-only finance preview."""

from django.core.exceptions import ImproperlyConfigured

from .settings import *  # noqa: F403

preview = BASE_DIR / ".storefront-preview" / "finance"  # noqa: F405
database = DATABASES["default"]  # noqa: F405
if (
    not (DEBUG and TESTING and ISOLATED_TOPUPS and ISOLATED_REFUNDS)  # noqa: F405
    or database["NAME"] != "rentiva_finance_preview"
    or database["HOST"] != str(preview)
    or database["PORT"] != "55439"
    or preview.is_symlink()
    or preview.parent.is_symlink()
    or str(PRIVATE_MEDIA_ROOT) != str(preview / "private")  # noqa: F405
):
    raise ImproperlyConfigured(
        "Start the isolated finance preview with scripts/preview_storefront.sh --finance."
    )

CSRF_COOKIE_NAME = "rentiva_finance_preview_csrf"
SESSION_COOKIE_NAME = "rentiva_finance_preview_session"
LANGUAGE_COOKIE_NAME = "rentiva_finance_preview_language"
REFRESH_COOKIE_NAME = "rentiva_finance_preview_refresh"
GUEST_CART_COOKIE_NAME = "rentiva_finance_preview_cart"
ASSISTANT_GUEST_COOKIE_NAME = "rentiva_finance_preview_assistant"
