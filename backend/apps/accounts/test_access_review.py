"""Defects found in the slice 4 review. See docs/backend/REVIEW.md."""

from unittest.mock import patch

from django.core.cache import cache
from django.test import TestCase
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from .emails import build_user_token
from .google_auth import get_or_create_user_from_google
from .models import User

PASSWORD = "Str0ng-pass-1"


class ReviewCase(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            username="ahmed", email="ahmed@example.test", password=PASSWORD,
        )
        self.client = APIClient(raise_request_exception=False)


class LoginHasOneDoorTests(ReviewCase):
    """djoser's own JWT patterns have no `$` and an optional slash."""

    def test_near_misses_of_the_login_and_refresh_paths_do_not_exist(self):
        for path in ("jwt/create", "jwt/createX", "jwt/create/x", "jwt/refresh", "jwt/refreshX"):
            with self.subTest(path=path):
                response = self.client.post(
                    f"/api/v1/auth/{path}",
                    {"email": self.user.email, "password": PASSWORD},
                    format="json",
                )
                # 301 is APPEND_SLASH pointing at the protected path.
                self.assertIn(response.status_code, (301, 404))

    def test_the_documented_verify_endpoint_remains(self):
        token = str(RefreshToken.for_user(self.user).access_token)
        response = self.client.post("/api/v1/auth/jwt/verify/", {"token": token}, format="json")
        self.assertEqual(response.status_code, 200)


class AccountUpdateTests(ReviewCase):
    def test_a_username_taken_in_another_case_is_a_field_error(self):
        other = User.objects.create_user(username="other", email="other@example.test")
        self.client.force_authenticate(other)
        response = self.client.patch(
            "/api/v1/auth/users/me/", {"username": "Ahmed"}, format="json"
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("username", response.data)

    def test_my_own_username_in_another_case_is_accepted(self):
        self.client.force_authenticate(self.user)
        response = self.client.patch(
            "/api/v1/auth/users/me/", {"username": "Ahmed"}, format="json"
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["username"], "ahmed")

    def confirm_email(self):
        uid, token = build_user_token(self.user, "confirm_email")
        return self.client.post(
            "/api/v1/auth/users/confirm-email-change/",
            {"uid": uid, "token": token},
            format="json",
        )

    def test_a_banned_account_cannot_move_its_address(self):
        self.user.pending_email = "new@example.test"
        self.user.is_banned = True
        self.user.save()
        self.assertEqual(self.confirm_email().status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "ahmed@example.test")

    def test_an_address_taken_between_the_check_and_the_write_is_a_400(self):
        self.user.pending_email = "new@example.test"
        self.user.save()
        User.objects.create_user(username="fast", email="new@example.test")
        with patch("django.db.models.query.QuerySet.exists", return_value=False):
            self.assertEqual(self.confirm_email().status_code, 400)
        self.user.refresh_from_db()
        self.assertEqual(self.user.email, "ahmed@example.test")

    def test_two_first_google_sign_ins_share_one_account(self):
        existing = User.objects.create_user(username="racer", email="racer@gmail.com")
        with patch("django.db.models.query.QuerySet.exists", return_value=False):
            user = get_or_create_user_from_google({"email": "racer@gmail.com"})
        self.assertEqual(user.pk, existing.pk)
