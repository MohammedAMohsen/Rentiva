"""Independent HTTP regressions for the slice13 language audit."""

from datetime import date, timedelta
from unittest.mock import patch

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.test import APITestCase
from rest_framework_simplejwt.tokens import RefreshToken

from apps.rentals.booking_fixtures import customer_fixture, set_booking_gate
from apps.rentals.models import Booking, Cart, MergeIntent, Unit
from apps.rentals.test_booking import cart_quote
from apps.rentals.test_capacity import make_model
from apps.wallet.test_fixtures import account

from .emails import build_user_token
from .models import Profile


class ReviewerPortalLanguageTests(APITestCase):
    @classmethod
    def setUpTestData(cls):
        cls.owner = customer_fixture("review13-owner")
        manager = account("review13-manager", "settings.manage")
        set_booking_gate(manager, True)
        model = make_model()
        Unit.objects.create(model=model, asset_no="review13-unit")
        cart_quote(cls.owner, model)
        cls.cart = Cart.objects.get(owner=cls.owner)
        cls.booking = Booking.objects.create(customer=cls.owner)
        Profile.objects.filter(user=cls.owner).update(preferred_language="ar")

    def setUp(self):
        cache.clear()
        self.client.force_authenticate(self.owner)

    def assert_arabic_detail(self, response, status_code, code, source):
        self.assertEqual(response.status_code, status_code, response.data)
        self.assertEqual(response["Content-Language"], "ar")
        self.assertEqual(response.data["code"], code)
        self.assertNotEqual(str(response.data["detail"]), source)
        self.assertTrue(any("\u0600" <= char <= "\u06ff" for char in str(response.data["detail"])))

    def test_missing_refresh_cookie_error_uses_guest_arabic(self):
        self.client.force_authenticate(None)
        response = self.client.post(
            "/api/v1/auth/jwt/refresh/", {}, format="json", HTTP_ACCEPT_LANGUAGE="ar"
        )
        self.assert_arabic_detail(response, 401, "token_not_valid", "No refresh cookie.")

    def test_copy_into_nonempty_cart_error_uses_account_arabic(self):
        response = self.client.post(
            f"/api/v1/bookings/{self.booking.pk}/copy/",
            {"cart_revision": self.cart.revision},
            format="json",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assert_arabic_detail(
            response,
            409,
            "cart_revision_conflict",
            "Clear the current cart before copying booking choices.",
        )

    def test_quote_with_pending_merge_error_uses_account_arabic(self):
        guest = Cart.objects.create(
            guest_digest="review13-guest",
            expires_at=timezone.now() + timedelta(days=1),
        )
        MergeIntent.objects.create(
            account=self.owner,
            guest_cart=guest,
            account_revision=self.cart.revision,
            guest_revision=guest.revision,
        )
        response = self.client.post(
            "/api/v1/cart/quote/",
            {"revision": self.cart.revision, "agreement": {"kind": "personal"}},
            format="json",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assert_arabic_detail(
            response,
            409,
            "cart_revision_conflict",
            "Resolve the pending guest choices first.",
        )

    def test_support_entry_route_opens_assigned_conversations_without_queue_access(self):
        support = account("review13-support", "support")
        self.client.force_authenticate(support)
        response = self.client.get("/api/v1/staff/me/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["routes"], ["/conversations/"])
        self.assertEqual(self.client.get("/api/v1/conversations/").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/staff/conversations/").status_code, 403)

    def test_assignment_entry_route_opens_summary_queue_without_support_grant(self):
        assigner = account("review13-assigner", "support.assign")
        self.client.force_authenticate(assigner)
        response = self.client.get("/api/v1/staff/me/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["routes"], ["/staff/conversations/"])
        self.assertEqual(self.client.get("/api/v1/staff/conversations/").status_code, 200)

    def expired_cart_dates(self):
        Cart.objects.filter(pk=self.cart.pk).update(
            start_date=date(2000, 1, 3), end_date=date(2000, 1, 3)
        )

    def assert_arabic_preview_fields(self, preview):
        self.assertEqual(preview["code"], "invalid_rental_dates")
        detail = str(preview["fields"])
        self.assertNotIn("Choose dates within the local booking horizon.", detail)
        self.assertTrue(any("\u0600" <= char <= "\u06ff" for char in detail), detail)

    def test_success_cart_preview_translates_invalid_dates_for_account(self):
        self.expired_cart_dates()
        response = self.client.get("/api/v1/cart/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response["Content-Language"], "ar")
        self.assert_arabic_preview_fields(response.data["preview"])

    def test_conflict_cart_preview_translates_nested_invalid_dates_for_account(self):
        self.expired_cart_dates()
        response = self.client.patch(
            "/api/v1/cart/",
            {"revision": self.cart.revision + 1, "lines": []},
            format="json",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assertEqual(response.status_code, 409, response.data)
        self.assertEqual(response["Content-Language"], "ar")
        self.assert_arabic_preview_fields(response.data["cart"]["preview"])

    def test_success_cart_preview_translates_missing_settings_for_account(self):
        with patch("apps.rentals.quotes.current_operating_version", return_value=None):
            response = self.client.get("/api/v1/cart/", HTTP_ACCEPT_LANGUAGE="en")
        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response["Content-Language"], "ar")
        preview = response.data["preview"]
        self.assertEqual(preview["code"], "rental_settings_unavailable")
        self.assertNotEqual(
            str(preview["detail"]), "Headquarters rental settings are unavailable."
        )
        self.assertTrue(
            any("\u0600" <= char <= "\u06ff" for char in str(preview["detail"]))
        )

    def assert_arabic_success(self, response, status_code, source):
        self.assertEqual(response.status_code, status_code, response.data)
        self.assertEqual(response["Content-Language"], "ar")
        self.assertNotEqual(str(response.data["detail"]), source)
        self.assertTrue(
            any("\u0600" <= char <= "\u06ff" for char in str(response.data["detail"]))
        )

    def test_change_email_success_uses_account_arabic(self):
        self.owner.set_password("OriginalStrongPass963!")
        self.owner.save(update_fields=["password"])
        response = self.client.post(
            "/api/v1/auth/users/change-email/",
            {
                "email": "review13-new@example.test",
                "current_password": "OriginalStrongPass963!",
            },
            format="json",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assert_arabic_success(
            response, 200, "A verification email will be sent to your new address."
        )

    def test_confirm_email_change_success_uses_guest_arabic(self):
        self.owner.pending_email = "review13-new@example.test"
        self.owner.pending_email_set_at = timezone.now()
        self.owner.save(update_fields=["pending_email", "pending_email_set_at"])
        uid, token = build_user_token(self.owner, "confirm_email")
        self.client.force_authenticate(None)
        response = self.client.post(
            "/api/v1/auth/users/confirm-email-change/",
            {"uid": uid, "token": token},
            format="json",
            HTTP_ACCEPT_LANGUAGE="ar",
        )
        self.assert_arabic_success(
            response, 200, "Email changed successfully. Please log in again."
        )

    def test_set_new_password_success_uses_account_arabic(self):
        response = self.client.post(
            "/api/v1/auth/users/set-new-password/",
            {"new_password": "NewSecurePass963!"},
            format="json",
            HTTP_ACCEPT_LANGUAGE="en",
        )
        self.assert_arabic_success(response, 200, "Password has been set successfully.")

    def test_logout_success_uses_account_arabic(self):
        self.client.cookies[settings.REFRESH_COOKIE_NAME] = str(
            RefreshToken.for_user(self.owner)
        )
        response = self.client.post(
            "/api/v1/auth/users/logout/", {}, format="json", HTTP_ACCEPT_LANGUAGE="en"
        )
        self.assert_arabic_success(response, 205, "Successfully logged out.")
