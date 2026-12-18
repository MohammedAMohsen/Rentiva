from django.conf import settings
from django.utils import translation
from django.utils.cache import patch_vary_headers
from rest_framework.exceptions import ErrorDetail

from apps.accounts.emails import language_for


class AdminLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        prefix = f"/{settings.ADMIN_URL}"
        if request.path_info != prefix.rstrip("/") and not request.path_info.startswith(prefix):
            return self.get_response(request)
        request.LANGUAGE_CODE = "en"
        with translation.override("en"):
            response = self.get_response(request)
        response["Content-Language"] = "en"
        return response


def translate_errors(value):
    if isinstance(value, dict):
        return {
            key: item if key == "code" else translate_errors(item) for key, item in value.items()
        }
    if isinstance(value, list):
        return [translate_errors(item) for item in value]
    if isinstance(value, ErrorDetail):
        return ErrorDetail(translation.gettext(str(value)), code=value.code)
    return value


class ApiLanguageMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if not request.path.startswith("/api/"):
            return self.get_response(request)
        # Guest header first; JWT authentication replaces it with the account
        # preference. The override restores the worker/thread language afterwards.
        with translation.override(translation.get_language_from_request(request)):
            response = self.get_response(request)
        context = getattr(response, "renderer_context", None)
        api_request = context.get("request") if context else None
        if api_request is not None and api_request.user.is_authenticated:
            locale = language_for(api_request.user)
        else:
            locale = translation.get_language_from_request(request).split("-")[0]
        if getattr(request.resolver_match, "url_name", None) == "public-catalog-snapshot":
            # The cacheable bilingual projection is independent of credentials
            # and browser language. It must never acquire a private preference.
            return response
        response["Content-Language"] = locale
        patch_vary_headers(response, ["Accept-Language", "Authorization", "Cookie"])
        if hasattr(response, "data"):
            data = response.data
            containers = [data]
            if isinstance(data, dict) and isinstance(data.get("cart"), dict):
                containers.append(data["cart"])
            problems = [
                container["preview"]
                for container in containers
                if isinstance(container, dict)
                and isinstance(container.get("preview"), dict)
                and container["preview"].get("code")
                in {
                    "invalid_rental_dates",
                    "rental_settings_unavailable",
                }
            ]
            has_detail = isinstance(data, dict) and "detail" in data
            if response.status_code >= 400 or has_detail or problems:
                with translation.override(locale):
                    if has_detail:
                        data["detail"] = translation.gettext(str(data["detail"]))
                        if "fields" in data:
                            data["fields"] = translate_errors(data["fields"])
                    elif response.status_code >= 400:
                        response.data = translate_errors(data)
                    # Only these server-generated preview problems contain display
                    # errors. Agreement/catalog/customer text is never translated.
                    for problem in problems:
                        if "detail" in problem:
                            problem["detail"] = translation.gettext(str(problem["detail"]))
                        if "fields" in problem:
                            problem["fields"] = translate_errors(problem["fields"])
                    if response.is_rendered:
                        response.content = response.rendered_content
                        if response.has_header("Content-Length"):
                            response["Content-Length"] = len(response.content)
        return response
