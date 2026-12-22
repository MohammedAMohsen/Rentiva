"""Django settings for the loopback accounts preview and its manual commands."""

import os
import sys
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from dotenv import dotenv_values

from .accounts_preview_db import database_settings

backend = Path(__file__).resolve().parent.parent
options = dotenv_values(backend / ".env", interpolate=False)
database = database_settings(backend, options)
preview = Path(database["DB_HOST"])
try:
    secret = (preview / "django-key").read_text().strip()
except FileNotFoundError:
    raise ImproperlyConfigured(
        "Start the accounts preview with backend/scripts/preview_storefront.sh --accounts first."
    ) from None

running_tests = sys.argv[1:2] == ["test"]
os.environ.update({
    **database,
    "PYTHON_DOTENV_DISABLED": "1",
    "PYTEST_VERSION": "rentiva-storefront-preview",
    "DEBUG": "True",
    "ALLOWED_HOSTS": "127.0.0.1,localhost,127.0.0.2",
    "SECRET_KEY": secret,
    "PRIVATE_MEDIA_ROOT": str(preview / "private"),
    "REDIS_URL": "redis://127.0.0.2:56382",
    "FRONTEND_URL": "localhost:8042",
    "GOOGLE_CLIENT_ID": options.get("ACCOUNTS_PREVIEW_GOOGLE_CLIENT_ID") or "",
    "RENTIVA_ACCOUNTS_PREVIEW": str(not running_tests),
})
os.environ.setdefault("RENTIVA_ACCOUNTS_SMTP", options.get("ACCOUNTS_PREVIEW_SMTP") or "False")

from .settings import *  # noqa: E402,F403

if STAFF_PORTAL_PASSKEYS:  # noqa: F405
    STAFF_PORTAL_ORIGIN = "http://localhost:8042"
    STAFF_PORTAL_RP_ID = "localhost"

# Allow synthetic top-ups on this exact accounts database without changing its
# published operating configuration, booking gate, or existing balances.
ACCOUNTS_FINANCE_PREVIEW = (
    ACCOUNTS_MAIL_PREVIEW  # noqa: F405
    and os.getenv("RENTIVA_ACCOUNTS_FINANCE") == "True"
)
if ACCOUNTS_FINANCE_PREVIEW:
    ISOLATED_TOPUPS = True
    ISOLATED_REFUNDS = True

# Browsers share host cookies across ports, including the storefront on 8041.
CSRF_COOKIE_NAME = "rentiva_accounts_preview_csrf"
SESSION_COOKIE_NAME = "rentiva_accounts_preview_session"
LANGUAGE_COOKIE_NAME = "rentiva_accounts_preview_language"
REFRESH_COOKIE_NAME = "rentiva_accounts_preview_refresh"
GUEST_CART_COOKIE_NAME = "rentiva_accounts_preview_cart"
ASSISTANT_GUEST_COOKIE_NAME = "rentiva_accounts_preview_assistant"
