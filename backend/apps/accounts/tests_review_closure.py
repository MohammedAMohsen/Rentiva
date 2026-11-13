from django.core.cache import cache
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from apps.wallet.test_fixtures import account

from .models import User


@override_settings(ISOLATED_ACCOUNT_CLOSURE=True)
class ClosurePlaceholderReviewTests(TestCase):
    def setUp(self):
        cache.clear()
        self.owner = account("review-close-owner")
        self.password = "ReviewClosurePass123"
        self.owner.set_password(self.password)
        self.owner.save(update_fields=["password"])
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def assert_closes_without_changing_other(self, other):
        expected = (other.username, other.email)
        response = self.client.delete(
            "/api/v1/auth/users/me/",
            {"current_password": self.password},
            format="json",
        )
        self.assertEqual(response.status_code, 204, response.data)
        self.owner.refresh_from_db()
        other.refresh_from_db()
        self.assertIsNotNone(self.owner.closed_at)
        self.assertEqual((other.username, other.email), expected)
        self.assertNotEqual(self.owner.username, other.username)
        self.assertNotEqual(self.owner.email.lower(), other.email.lower())

    def test_existing_username_cannot_prevent_closure(self):
        other = User.objects.create_user(
            username=f"closed_{self.owner.pk}", email="review-existing-name@example.test"
        )
        self.assert_closes_without_changing_other(other)

    def test_existing_email_cannot_prevent_closure(self):
        other = User.objects.create_user(
            username="review-existing-address", email=f"closed-{self.owner.pk}@closed.invalid"
        )
        self.assert_closes_without_changing_other(other)
