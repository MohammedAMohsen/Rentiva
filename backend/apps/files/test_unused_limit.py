"""One account cannot fill the disk with uploads it never uses."""

from datetime import timedelta
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.test import TestCase, override_settings
from django.utils import timezone

from apps.accounts.models import StaffAccess, User

from .models import FileObject
from .services import MAX_UNUSED_FILES, TooManyUnusedFiles, create_upload


@override_settings(DEMO_MODE=True)
class UnusedFileLimitTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", email="owner@example.test")

    def fill(self, purpose, count=MAX_UNUSED_FILES):
        FileObject.objects.bulk_create(
            FileObject(
                owner=self.owner, purpose=purpose, source_key=f"{purpose}-s{n}",
                storage_key=f"{purpose}-d{n}", expires_at=timezone.now() + timedelta(hours=1),
            )
            for n in range(count)
        )

    def upload(self, purpose="avatar"):
        return create_upload(self.owner, ContentFile(b"x", name="a"), purpose)

    def test_the_twenty_first_unused_file_is_refused_across_purposes(self):
        self.fill("avatar", MAX_UNUSED_FILES - 1)
        self.upload("transfer_proof")
        for purpose in ("avatar", "transfer_proof", "support_image"):
            with self.assertRaises(TooManyUnusedFiles):
                self.upload(purpose)
        self.assertEqual(FileObject.objects.count(), MAX_UNUSED_FILES)

    def test_the_api_answers_with_a_stable_code(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        from rest_framework.test import APIClient

        self.fill("avatar")
        client = APIClient()
        client.force_authenticate(self.owner)
        response = client.post(
            "/api/v1/files/",
            {"purpose": "avatar", "file": SimpleUploadedFile("a.png", b"x")},
            format="multipart",
        )
        self.assertEqual(
            (response.status_code, response.data["code"]), (409, "too_many_unused_files")
        )

    def test_used_and_expired_files_and_other_accounts_do_not_count(self):
        self.fill("avatar")
        used, expired = FileObject.objects.order_by("pk")[:2]
        self.owner.profile.avatar_file = used
        self.owner.profile.save()
        self.upload()
        FileObject.objects.filter(pk=expired.pk).update(expires_at=timezone.now())
        self.upload()
        with self.assertRaises(TooManyUnusedFiles):
            self.upload()
        other = User.objects.create_user(username="other", email="other@example.test")
        create_upload(other, ContentFile(b"x", name="a"), "avatar")

    def test_staff_can_upload_a_whole_catalog_before_linking_it(self):
        StaffAccess.objects.filter(user=self.owner).update(grants=["catalog.manage"])
        self.fill("catalog_image", MAX_UNUSED_FILES * 3)
        self.upload("catalog_image")
        # And those pictures leave the personal allowance untouched.
        self.upload("avatar")

    def test_the_limit_is_checked_before_anything_is_stored(self):
        self.fill("avatar")
        with patch("apps.files.services.private_storage") as storage:
            with self.captureOnCommitCallbacks(execute=True):
                with self.assertRaises(TooManyUnusedFiles):
                    self.upload()
        storage.assert_not_called()
