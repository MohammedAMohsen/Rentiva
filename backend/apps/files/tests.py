import hashlib
import tempfile
from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.contrib import admin
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.admin import ProfileAdmin, ProfileInline
from apps.accounts.models import User

from .models import FileObject
from .services import cleanup_file, process_file
from .storage import private_storage


def image_upload(format="PNG", *, size=(32, 24), exif=None):
    buffer = BytesIO()
    image = Image.new("RGB", size, color="red")
    image.save(buffer, format=format, **({"exif": exif} if exif else {}))
    return SimpleUploadedFile("portrait.bin", buffer.getvalue(), content_type="image/png")


class PrivateAvatarTests(TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.override = override_settings(PRIVATE_MEDIA_ROOT=self.directory.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.owner = User.objects.create_user(username="owner", email="owner@example.test")
        self.other = User.objects.create_user(username="other", email="other@example.test")
        self.client = APIClient()
        self.client.force_authenticate(self.owner)

    def upload(self, upload=None):
        with self.captureOnCommitCallbacks(execute=True):
            response = self.client.post(
                "/api/v1/files/",
                {"purpose": "avatar", "file": upload or image_upload()},
                format="multipart",
            )
        self.assertEqual(response.status_code, 202, response.data)
        return FileObject.objects.get(public_id=response.data["id"])

    def link(self, item):
        return self.client.patch(
            "/api/v1/profile/me/",
            {"avatar_file": str(item.public_id)},
            format="json",
        )

    def descriptor(self):
        return self.client.get("/api/v1/profile/me/").data["avatar"]

    def download(self, descriptor=None):
        descriptor = descriptor or self.descriptor()
        return self.client.get(
            descriptor["download_url"],
            HTTP_X_FILE_REFERENCE=descriptor["download_reference"],
        )

    def test_anonymous_cannot_upload_or_read_files(self):
        item = self.upload()
        self.client.force_authenticate(None)
        for path in (
            f"/api/v1/files/{item.public_id}/",
            f"/api/v1/files/{item.public_id}/download/",
        ):
            self.assertEqual(self.client.get(path).status_code, 401)
        self.assertEqual(self.client.post("/api/v1/files/", {}).status_code, 401)

    def test_other_customer_and_staff_cannot_read_or_link_the_file(self):
        item = self.upload()
        self.assertEqual(self.link(item).status_code, 200)
        descriptor = self.descriptor()
        self.other.is_staff = True
        self.other.is_superuser = True
        self.other.save()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.link(item).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/files/{item.public_id}/").status_code, 404)
        self.assertEqual(self.download(descriptor).status_code, 404)

    def test_missing_photo_and_clear_are_optional_private_account_states(self):
        self.assertIsNone(self.descriptor())
        item = self.upload()
        response = self.link(item)
        self.assertEqual(response.status_code, 200)
        self.assertNotIn("avatar_file", response.data)
        response = self.client.patch("/api/v1/profile/me/", {"avatar_file": None}, format="json")
        self.assertEqual(response.status_code, 200)
        self.assertIsNone(response.data["avatar"])
        self.assertTrue(FileObject.objects.filter(pk=item.pk).exists())

    def test_valid_formats_are_reencoded_and_longest_side_is_512(self):
        for format in ("JPEG", "PNG", "WEBP"):
            with self.subTest(format=format):
                item = self.upload(image_upload(format, size=(700, 350)))
                self.assertEqual(item.state, "ready")
                with private_storage().open(item.storage_key, "rb") as handle:
                    with Image.open(handle) as decoded:
                        self.assertEqual(decoded.format, "WEBP")
                        self.assertEqual(decoded.size, (512, 256))
                self.assertFalse(private_storage().exists(item.source_key))

    def test_exif_is_removed_and_orientation_applied(self):
        exif = Image.Exif()
        exif[274] = 6
        exif[315] = "Private camera owner"
        item = self.upload(image_upload("JPEG", size=(70, 30), exif=exif))
        with private_storage().open(item.storage_key, "rb") as handle:
            with Image.open(handle) as decoded:
                self.assertEqual(decoded.size, (30, 70))
                self.assertFalse(decoded.getexif())

    def test_invalid_actual_content_is_rejected_and_polling_reports_422(self):
        for content in (b"<svg></svg>", b"<html>not an image</html>"):
            item = self.upload(SimpleUploadedFile("image.png", content, "image/png"))
            self.assertEqual(item.state, "rejected")
            response = self.client.get(f"/api/v1/files/{item.public_id}/")
            self.assertEqual(response.status_code, 422)
            self.assertEqual(response.data["error_code"], "file_invalid")

    def test_nonallowed_decoder_and_pixel_ceiling_are_rejected(self):
        self.assertEqual(self.upload(image_upload("BMP")).state, "rejected")
        with patch("apps.accounts.validators.image.MAX_IMAGE_PIXELS", 100):
            self.assertEqual(self.upload(image_upload(size=(11, 10))).state, "rejected")

    def test_upload_byte_limit_returns_413_before_private_storage(self):
        response = self.client.post(
            "/api/v1/files/",
            {
                "purpose": "avatar",
                "file": SimpleUploadedFile("large.png", b"x" * (10 * 1024 * 1024 + 1)),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, 413)
        self.assertFalse(FileObject.objects.exists())

    def test_storage_files_and_directories_have_private_modes(self):
        item = self.upload()
        path = private_storage().path(item.storage_key)
        from pathlib import Path

        self.assertEqual(Path(path).stat().st_mode & 0o777, 0o600)
        self.assertEqual(Path(path).parent.stat().st_mode & 0o777, 0o700)

    def test_pending_wrong_purpose_and_expired_files_preserve_old_avatar(self):
        old = self.upload()
        self.assertEqual(self.link(old).status_code, 200)
        with patch("apps.files.tasks.enqueue_file"):
            new = self.upload()
        self.assertEqual(self.link(new).status_code, 409)
        FileObject.objects.filter(pk=new.pk).update(state="ready", purpose="transfer-proof")
        self.assertEqual(self.link(new).status_code, 400)
        FileObject.objects.filter(pk=new.pk).update(
            purpose="avatar",
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.assertEqual(self.link(new).status_code, 409)
        self.owner.profile.refresh_from_db()
        self.assertEqual(self.owner.profile.avatar_file_id, old.pk)

    def test_worker_io_failure_keeps_old_link_and_can_resume(self):
        old = self.upload()
        self.link(old)
        with patch("apps.files.tasks.enqueue_file"):
            new = self.upload()
        with patch("apps.files.services.private_storage", side_effect=OSError):
            with self.assertRaises(OSError):
                process_file(new.pk)
        new.refresh_from_db()
        self.assertEqual(new.state, "pending")
        process_file(new.pk)
        new.refresh_from_db()
        self.assertEqual(new.state, "ready")
        self.owner.profile.refresh_from_db()
        self.assertEqual(self.owner.profile.avatar_file_id, old.pk)

    def test_download_needs_current_link_auth_reference_and_unchanged_bytes(self):
        item = self.upload()
        self.link(item)
        descriptor = self.descriptor()
        response = self.download(descriptor)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "private, no-store")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")
        self.assertEqual(
            hashlib.sha256(b"".join(response.streaming_content)).hexdigest(), item.checksum
        )
        self.assertEqual(self.client.get(descriptor["download_url"]).status_code, 404)
        with patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 301):
            self.assertEqual(self.download(descriptor).status_code, 404)
        self.client.patch("/api/v1/profile/me/", {"avatar_file": None}, format="json")
        self.assertEqual(self.download(descriptor).status_code, 404)
        self.link(item)
        with private_storage().open(item.storage_key, "wb") as handle:
            handle.write(b"changed bytes")
        self.assertEqual(self.download().status_code, 503)

    def test_public_media_private_paths_and_admin_do_not_bypass_access(self):
        item = self.upload()
        for prefix in ("/media/", "/private/", "/private-media/"):
            self.assertEqual(self.client.get(prefix + item.storage_key).status_code, 404)
        file_admin = admin.site.get_model_admin(FileObject)
        self.assertTrue({"storage_key", "source_key", "checksum"}.issubset(file_admin.exclude))
        self.assertIn("avatar_file", ProfileAdmin.exclude)
        self.assertIn("avatar_file", ProfileInline.exclude)

    def test_metadata_never_exposes_storage_and_profile_read_has_one_query(self):
        item = self.upload()
        self.link(item)
        response = self.client.get(f"/api/v1/files/{item.public_id}/")
        self.assertNotIn("storage_key", response.data)
        self.assertNotIn("owner", response.data)
        self.assertNotIn("checksum", response.data)
        with self.assertNumQueries(1):
            self.client.get("/api/v1/profile/me/")

    def test_replacement_is_reference_aware_and_processing_is_idempotent(self):
        old = self.upload()
        self.link(old)
        new = self.upload()
        self.link(new)
        original = new.checksum
        process_file(new.pk)
        new.refresh_from_db()
        self.assertEqual(new.checksum, original)
        FileObject.objects.filter(pk__in=[old.pk, new.pk]).update(
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.assertFalse(cleanup_file(new.pk))
        self.assertTrue(cleanup_file(old.pk))
        self.assertTrue(private_storage().exists(new.storage_key))

    def test_cleanup_preserves_retained_held_and_other_purpose_files(self):
        for values in (
            {"preservation_hold": True},
            {"retained_until": timezone.now() + timedelta(days=1)},
            {"purpose": "transfer-proof"},
        ):
            item = self.upload()
            FileObject.objects.filter(pk=item.pk).update(
                expires_at=timezone.now() - timedelta(days=1),
                **values,
            )
            self.assertFalse(cleanup_file(item.pk))
            self.assertTrue(private_storage().exists(item.storage_key))

    def test_broker_failure_keeps_pending_row_for_recovery(self):
        from kombu.exceptions import OperationalError

        with patch("apps.files.tasks.process_private_file.delay", side_effect=OperationalError):
            item = self.upload()
        self.assertEqual(item.state, "pending")
        process_file(item.pk)
        item.refresh_from_db()
        self.assertEqual(item.state, "ready")

    def test_unsupported_purpose_and_bad_profile_reference_are_400(self):
        response = self.client.post(
            "/api/v1/files/",
            {"purpose": "proof", "file": image_upload()},
            format="multipart",
        )
        self.assertEqual(response.status_code, 400)
        response = self.client.patch("/api/v1/profile/me/", {"avatar_file": []}, format="json")
        self.assertEqual(response.status_code, 400)

    def test_upload_scope_throttles_the_eleventh_request(self):
        from django.core.cache import cache

        cache.clear()
        for _ in range(10):
            self.assertEqual(self.client.post("/api/v1/files/", {}).status_code, 400)
        self.assertEqual(self.client.post("/api/v1/files/", {}).status_code, 429)

    @override_settings(CORS_ALLOWED_ORIGINS=["http://localhost:5173"])
    def test_allowed_frontend_can_preflight_the_private_reference_header(self):
        response = self.client.options(
            "/api/v1/files/00000000-0000-4000-8000-000000000001/download/",
            HTTP_ORIGIN="http://localhost:5173",
            HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET",
            HTTP_ACCESS_CONTROL_REQUEST_HEADERS="authorization,x-file-reference",
        )
        self.assertEqual(response["Access-Control-Allow-Origin"], "http://localhost:5173")
        self.assertIn("x-file-reference", response["Access-Control-Allow-Headers"])


class PrivateUploadFailureTests(TransactionTestCase):
    def test_upload_storage_failure_is_503_without_changing_profile(self):
        from .services import create_upload, update_profile

        with (
            tempfile.TemporaryDirectory() as directory,
            override_settings(PRIVATE_MEDIA_ROOT=directory),
        ):
            owner = User.objects.create_user(username="uploadfailure", email="failure@example.test")
            old = create_upload(owner, image_upload(), "avatar")
            update_profile(owner.profile, {"avatar_file": old.public_id})
            client = APIClient()
            client.force_authenticate(owner)
            with patch("apps.files.services.private_storage", side_effect=OSError):
                response = client.post(
                    "/api/v1/files/",
                    {"purpose": "avatar", "file": image_upload()},
                    format="multipart",
                )
            self.assertEqual(response.status_code, 503)
            owner.profile.refresh_from_db()
            self.assertEqual(owner.profile.avatar_file_id, old.pk)
            self.assertTrue(FileObject.objects.filter(state="rejected").exists())
