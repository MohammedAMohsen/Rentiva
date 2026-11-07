from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User


class BrowserSessionTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="browser", email="browser@example.com", password="StrongPass123"
        )
        self.client = APIClient(enforce_csrf_checks=True)
        self.client.get("/api/v1/auth/csrf/")

    def headers(self, **extra):
        return {"HTTP_X_CSRFTOKEN": self.client.cookies[settings.CSRF_COOKIE_NAME].value, **extra}

    def login(self, **extra):
        return self.client.post(
            "/api/v1/auth/jwt/create/",
            {
                "email": self.user.email,
                "password": "StrongPass123",
            },
            format="json",
            **self.headers(**extra),
        )

    def test_bootstrap_sets_a_masked_token_and_is_not_cached(self):
        response = self.client.get("/api/v1/auth/csrf/")
        self.assertEqual(response.status_code, 200)
        self.assertIn("csrfToken", response.data)
        self.assertNotEqual(
            response.data["csrfToken"], self.client.cookies[settings.CSRF_COOKIE_NAME].value
        )
        self.assertEqual(response["Cache-Control"], "no-store")

    def test_login_without_csrf_is_refused(self):
        response = self.client.post(
            "/api/v1/auth/jwt/create/",
            {
                "email": self.user.email,
                "password": "StrongPass123",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertEqual(response.data["code"], "csrf_failed")
        self.assertNotIn(settings.REFRESH_COOKIE_NAME, response.cookies)

    def test_login_with_wrong_csrf_is_refused(self):
        response = self.client.post(
            "/api/v1/auth/jwt/create/",
            {
                "email": self.user.email,
                "password": "StrongPass123",
            },
            format="json",
            HTTP_X_CSRFTOKEN="a" * 64,
        )
        self.assertEqual(response.status_code, 403)

    def test_login_returns_only_access_and_rotates_csrf(self):
        previous = self.client.cookies[settings.CSRF_COOKIE_NAME].value
        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"access"})
        cookie = response.cookies[settings.REFRESH_COOKIE_NAME]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        self.assertEqual(cookie["path"], "/api/v1/auth/")
        self.assertEqual(cookie["domain"], "")
        self.assertNotEqual(previous, self.client.cookies[settings.CSRF_COOKIE_NAME].value)

    @override_settings(DEBUG=False)
    def test_refresh_cookie_is_secure_in_production(self):
        response = self.login(secure=True, HTTP_ORIGIN="https://testserver")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.cookies[settings.REFRESH_COOKIE_NAME]["secure"])

    def test_refresh_requires_csrf_and_does_not_consume_the_token_on_rejection(self):
        self.login()
        token = self.client.cookies[settings.REFRESH_COOKIE_NAME].value
        response = self.client.post("/api/v1/auth/jwt/refresh/", {}, format="json")
        self.assertEqual(response.status_code, 403)
        RefreshToken(token)  # Still valid, not blacklisted by the rejected request.

    def test_refresh_rotates_and_replay_is_refused(self):
        self.login()
        old = self.client.cookies[settings.REFRESH_COOKIE_NAME].value
        response = self.client.post(
            "/api/v1/auth/jwt/refresh/", {}, format="json", **self.headers()
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(set(response.data), {"access"})
        self.assertNotEqual(old, self.client.cookies[settings.REFRESH_COOKIE_NAME].value)
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = old
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/jwt/refresh/", {}, format="json", **self.headers()
            ).status_code,
            401,
        )

    def test_missing_or_invalid_refresh_cookie_is_refused(self):
        for value in ("", "invalid-token"):
            self.client.cookies[settings.REFRESH_COOKIE_NAME] = value
            self.assertEqual(
                self.client.post(
                    "/api/v1/auth/jwt/refresh/", {}, format="json", **self.headers()
                ).status_code,
                401,
            )

    def test_json_refresh_transport_is_closed_even_with_a_valid_cookie(self):
        self.login()
        response = self.client.post(
            "/api/v1/auth/jwt/refresh/",
            {
                "refresh": self.client.cookies[settings.REFRESH_COOKIE_NAME].value,
            },
            format="json",
            **self.headers(),
        )
        self.assertEqual(response.status_code, 400)

    def test_cookie_alone_does_not_authorize_private_api_access(self):
        self.login()
        self.assertEqual(self.client.get("/api/v1/profile/me/").status_code, 401)

    def test_logout_requires_csrf_then_clears_and_revokes_the_owned_session(self):
        access = self.login().data["access"]
        token = self.client.cookies[settings.REFRESH_COOKIE_NAME].value
        auth = {"HTTP_AUTHORIZATION": f"Bearer {access}"}
        self.assertEqual(
            self.client.post("/api/v1/auth/users/logout/", {}, format="json", **auth).status_code,
            403,
        )
        response = self.client.post(
            "/api/v1/auth/users/logout/", {}, format="json", **self.headers(**auth)
        )
        self.assertEqual(response.status_code, 205)
        self.assertEqual(response.cookies[settings.REFRESH_COOKIE_NAME]["max-age"], 0)
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = token
        self.assertEqual(
            self.client.post(
                "/api/v1/auth/jwt/refresh/", {}, format="json", **self.headers()
            ).status_code,
            401,
        )

    def test_logout_cannot_revoke_another_account_session(self):
        access = self.login().data["access"]
        other = User.objects.create_user(username="otherbrowser", email="otherbrowser@example.com")
        victim = str(RefreshToken.for_user(other))
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = victim
        response = self.client.post(
            "/api/v1/auth/users/logout/",
            {},
            format="json",
            **self.headers(HTTP_AUTHORIZATION=f"Bearer {access}"),
        )
        self.assertEqual(response.status_code, 400)
        RefreshToken(victim)

    def test_hostile_origin_is_refused_even_with_a_valid_csrf_token(self):
        response = self.login(HTTP_ORIGIN="https://hostile.example")
        self.assertEqual(response.status_code, 403)
        self.assertNotIn("Access-Control-Allow-Origin", response)

    @override_settings(
        CSRF_TRUSTED_ORIGINS=["http://localhost:5173"],
        CORS_ALLOWED_ORIGINS=["http://localhost:5173"],
    )
    def test_trusted_development_origin_supports_credentials(self):
        response = self.login(HTTP_ORIGIN="http://localhost:5173")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://localhost:5173")
        self.assertEqual(response["Access-Control-Allow-Credentials"], "true")

    def test_google_entry_requires_csrf_before_token_verification(self):
        with patch("apps.accounts.views.verify_google_token") as verifier:
            response = self.client.post("/api/v1/google/", {"token": "fake"}, format="json")
        self.assertEqual(response.status_code, 403)
        verifier.assert_not_called()
