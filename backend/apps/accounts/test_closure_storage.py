from pathlib import Path
from tempfile import TemporaryDirectory

from django.conf import settings
from django.contrib import admin
from django.core.cache import cache
from django.core.exceptions import ImproperlyConfigured
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings
from rest_framework.test import APIClient

from apps.accounts.models import User
from config.storage import validate_media_roots


class ClosureGuardTests(TestCase):
    def setUp(self):
        cache.clear()
        self.user = User.objects.create_user(
            email="closure@example.com", username="closure", password="StrongPass123"
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)

    def test_valid_password_does_not_delete_or_deactivate(self):
        response = self.client.delete(
            "/api/v1/auth/users/me/",
            {
                "current_password": "StrongPass123",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.data["code"], "account_closure_unavailable")
        self.user.refresh_from_db()
        self.assertTrue(self.user.is_active)

    def test_wrong_or_missing_password_is_still_refused(self):
        for data in ({}, {"current_password": "wrong"}):
            self.assertEqual(
                self.client.delete("/api/v1/auth/users/me/", data, format="json").status_code, 400
            )
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

    def test_unusable_password_is_not_a_closure_bypass(self):
        self.user.set_unusable_password()
        self.user.save(update_fields=["password"])
        self.assertEqual(
            self.client.delete(
                "/api/v1/auth/users/me/",
                {
                    "current_password": "anything",
                },
                format="json",
            ).status_code,
            400,
        )

    def test_admin_delete_and_bulk_delete_are_unavailable(self):
        self.user.is_staff = self.user.is_superuser = True
        request = RequestFactory().get("/admin/")
        request.user = self.user
        model_admin = admin.site._registry[User]
        self.assertFalse(model_admin.has_delete_permission(request, self.user))
        self.assertNotIn("delete_selected", model_admin.get_actions(request))


class PrivateStorageBoundaryTests(SimpleTestCase):
    def test_equal_or_nested_roots_are_rejected(self):
        for public, private in (
            ("/tmp/a", "/tmp/a"),
            ("/tmp/a", "/tmp/a/b"),
            ("/tmp/a/b", "/tmp/a"),
        ):
            with self.assertRaises(ImproperlyConfigured):
                validate_media_roots(public, private, "/tmp/project")

    def test_symlinks_do_not_bypass_the_boundary(self):
        with TemporaryDirectory() as folder:
            public = Path(folder) / "public"
            public.mkdir()
            alias = Path(folder) / "alias"
            alias.symlink_to(public, target_is_directory=True)
            with self.assertRaises(ImproperlyConfigured):
                validate_media_roots(public, alias / "secret", "/tmp/project")

    def test_production_private_storage_is_outside_code(self):
        with self.assertRaises(ImproperlyConfigured):
            validate_media_roots("/srv/public", "/srv/app/private", "/srv/app", production=True)
        self.assertEqual(
            validate_media_roots("/srv/public", "/srv/private", "/srv/app", production=True),
            Path("/srv/private"),
        )

    def test_debug_media_does_not_serve_the_private_root(self):
        with (
            TemporaryDirectory() as folder,
            override_settings(DEBUG=True, PRIVATE_MEDIA_ROOT=folder),
        ):
            (Path(folder) / "secret.txt").write_text("private fixture")
            for url in ("/private-media/secret.txt", "/media/secret.txt"):
                self.assertEqual(APIClient().get(url).status_code, 404)
            self.assertEqual(settings.PRIVATE_FILE_UPLOAD_PERMISSIONS, 0o600)
