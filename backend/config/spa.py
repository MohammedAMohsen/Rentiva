"""Serve the built SPA with HTTP status and indexing rules for public routes."""

import os
import re

from django.conf import settings
from django.http import HttpResponse, HttpResponseNotFound
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_safe

from apps.catalog.content_views import public_pages
from apps.catalog.queries import published_models, published_packages
from config.gunicorn_logging import MAIL_LINK_PREFIXES

_cache = {"mtime": None, "html": None}
_PUBLIC_PAGES = {
    "/", "/equipment", "/categories", "/packages", "/info", "/pickup", "/rental-policy",
}
_PUBLIC_DETAIL_PREFIXES = ("/equipment/", "/packages/", "/guides/", "/info/")
_PUBLISHED_PATH = re.compile(r"/(equipment|guides|packages|info)/([A-Za-z0-9_-]{1,80})")
_BOOKING_ID = r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"
_PRIVATE_SHELL = re.compile(
    r"/(?:login|register|forgot-password|resend-activation|account(?:/wallet(?:/[^/]+)*|/[^/]+)?"
    r"|assistant"
    rf"|(?i:cart(?:/checkout)?|checkout/{_BOOKING_ID}"
    rf"|account/(?:overview|quotes|bookings(?:/{_BOOKING_ID}(?:/amend|/cancel)?)?))"
    r"|(?i:staff)(?:/[^/]+)*"
    r"|(?:activate|reset-password|confirm-email)/[^/]+/[^/]+)"
)


def _shell():
    path = settings.SPA_INDEX
    try:
        mtime = os.stat(path).st_mtime
    except FileNotFoundError:
        return None
    if _cache["mtime"] != mtime:
        with open(path, encoding="utf-8") as handle:
            _cache.update(mtime=mtime, html=handle.read())
    return _cache["html"]


def _public_status(path):
    if path in _PUBLIC_PAGES:
        return True
    if path == "/equipment/compare":
        return None
    match = _PUBLISHED_PATH.fullmatch(path)
    if match is None:
        return False if path.startswith(_PUBLIC_DETAIL_PREFIXES) else None
    collection, slug = match.groups()
    if collection == "info":
        return any(page["slug"] == slug for page in public_pages())
    if collection == "packages":
        return published_packages().filter(slug=slug).exists()
    models = published_models().filter(slug=slug)
    if collection == "guides":
        return models.exclude(guide={}).exists()
    return models.exists()


@require_safe
# "Revalidate before reusing", not "never store": a deploy must not leave a
# visitor on an old index.html pointing at asset names that are gone.
@cache_control(no_cache=True)
def app_shell(request):
    html = _shell()
    if html is None:
        return HttpResponseNotFound(
            "The front end has not been built. Run `npm run build` in frontend/, "
            "or point SPA_INDEX at the built index.html."
        )
    path = request.path_info.rstrip("/") or "/"
    public = _public_status(path)
    response = HttpResponse(html, status=404 if public is False else 200)
    if _PRIVATE_SHELL.fullmatch(path):
        response["Cache-Control"] = "private, no-store"
    if path.startswith(MAIL_LINK_PREFIXES):
        response["Referrer-Policy"] = "no-referrer"
    elif settings.GOOGLE_CLIENT_ID:
        # Client-side navigation carries the current document's policy into sign-in.
        response["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
        response["Referrer-Policy"] = "strict-origin-when-cross-origin"
    query = set(request.GET)
    if path == "/equipment":
        query -= {"sector", "category"}
    if not public or query:
        response["X-Robots-Tag"] = "noindex, follow" if public else "noindex, nofollow"
    return response
