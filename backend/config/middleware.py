"""Project-wide middleware."""

from django.conf import settings
from django.http import JsonResponse
from django.utils.translation import gettext as _

# Not hardcoded, because ADMIN_URL moves the admin.
NOINDEX_PREFIXES = ("/api/", f"/{settings.ADMIN_URL}")


class NoIndexApiMiddleware:
    """Keep the API out of search results without keeping crawlers out of it.

    `Disallow: /api/` in robots.txt is a trap for a site drawn by JavaScript:
    Google renders the page, the page fetches /api/, robots.txt forbids it,
    and the empty state gets indexed. Crawlers must be able to fetch the API;
    they must only not list its JSON as pages.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/api/"):
            # Unmatched Django routes never reach DRF's exception handler.
            if response.status_code == 404 and not response.get("Content-Type", "").startswith(
                "application/json"
            ):
                response = JsonResponse(
                    {"detail": _("Not found."), "code": "not_found"}, status=404
                )
            published_image = (
                request.resolver_match is not None
                and request.resolver_match.url_name in {
                    "catalog-image", "catalog-image-large", "public-catalog-snapshot",
                }
                and response.status_code in (200, 304)
                and response.get("Cache-Control") == "public, max-age=0, must-revalidate"
            )
            if not published_image and response.get("Cache-Control") != "private, no-store":
                response["Cache-Control"] = "no-store"
        if request.path.startswith(NOINDEX_PREFIXES):
            response["X-Robots-Tag"] = "noindex, nofollow"
        return response
