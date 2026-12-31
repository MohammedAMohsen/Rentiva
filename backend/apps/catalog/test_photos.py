"""Who sees both versions of a photo, who chooses, and what the public then gets."""

from datetime import timedelta
from io import BytesIO
from unittest.mock import patch

from django.test import TestCase, override_settings
from django.utils import timezone
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import AuditEvent, StaffAccess, User
from apps.files.models import CatalogPhoto, FileObject
from apps.files.services import cleanup_file, create_upload
from apps.files.storage import private_storage
from apps.files.test_photos import PhotoCase, fake_process, picture

from .models import Brand, CatalogStatus, Category, EquipmentModel, ModelImage, Sector

CATALOG = "/api/v1/catalog/"
STAFF = "/api/v1/staff/catalog/"


class PhotoChoiceTests(PhotoCase, TestCase):
    def setUp(self):
        super().setUp()
        labels = {"ar": "كاميرات", "en": "Cameras"}
        sector = Sector.objects.create(slug="photo", labels=labels, published=True)
        category = Category.objects.create(sector=sector, slug="cameras", labels=labels)
        self.item = EquipmentModel.objects.create(
            slug="camera", sku="CAM", sku_key="cam", category=category,
            brand=Brand.objects.create(slug="brand", labels=labels),
            names={"ar": "كاميرا", "en": "Camera"}, status=CatalogStatus.PUBLISHED,
        )
        self.colleague = self.staff_member("colleague", "catalog.manage")
        self.operator = self.staff_member("operator", "operations")
        self.customer = User.objects.create_user(username="customer", email="c@example.test")
        self.staff = self.client_for(self.editor)
        self.public = APIClient()

    def staff_member(self, name, grant):
        user = User.objects.create_user(username=name, email=f"{name}@example.test")
        StaffAccess.objects.filter(user=user).update(grants=[grant])
        return user

    def client_for(self, user):
        client = APIClient()
        client.force_authenticate(user)
        return client

    def upload(self, **measured):
        with fake_process(**measured), self.captureOnCommitCallbacks(execute=True):
            file = create_upload(self.editor, picture(), "catalog_image")
        return file.public_id

    def link(self, file_id, position=0):
        response = self.staff.put(
            f"{STAFF}{self.item.pk}/images/{position}/", {"file_id": str(file_id)}, format="json",
        )
        self.assertEqual(response.status_code, 200, response.data)
        return response.data

    def choose(self, file_id, version="cutout", client=None):
        return (client or self.staff).patch(
            f"{STAFF}photos/{file_id}/", {"version": version}, format="json",
        )

    def preview(self, details, version, client=None, **headers):
        preview = details["versions"][version]["preview"]
        headers = headers or {"HTTP_X_FILE_REFERENCE": preview["download_reference"]}
        return (client or self.staff).get(preview["url"], **headers)

    def test_nothing_is_published_without_a_choice_and_the_choice_can_be_undone(self):
        file_id = self.upload()
        self.link(file_id)
        path = f"{CATALOG}images/{file_id}/"
        before = self.public.get(CATALOG).data["results"][0]["card_image"]
        self.assertEqual(before, {
            "position": 0, "labels": {}, "transparent": False,
            "url": f"http://testserver{path}",
            "small": {"url": f"http://testserver{path}", "width": 512, "height": 384},
            "large": {"url": f"http://testserver{path}large/", "width": 1200, "height": 900},
        })
        original = self.public.get(path)

        chosen = self.choose(file_id)
        self.assertEqual((chosen.status_code, chosen.data["version"]), (200, "cutout"))
        after = self.public.get(f"{CATALOG}camera/").data
        self.assertTrue(after["card_image"]["transparent"])
        self.assertEqual(after["card_image"], after["images"][0])
        for size, side in (("small", 512), ("large", 1200)):
            response = self.public.get(after["card_image"][size]["url"])
            self.assertEqual(response["Cache-Control"], "public, max-age=0, must-revalidate")
            with Image.open(BytesIO(b"".join(response.streaming_content))) as image:
                self.assertEqual((image.width, image.mode), (side, "RGBA"))
        # The address stays, so a browser that kept the old picture must be told.
        changed = self.public.get(path, HTTP_IF_NONE_MATCH=original["ETag"])
        self.assertEqual(changed.status_code, 200)

        self.assertEqual(self.choose(file_id, "original").status_code, 200)
        self.assertEqual(
            self.public.get(path, HTTP_IF_NONE_MATCH=original["ETag"]).status_code, 304
        )
        events = AuditEvent.objects.filter(action="catalog.image_version_chosen")
        self.assertEqual(
            {(event.actor_id, event.object_ref, event.changes["version"]) for event in events},
            {
                (self.editor.pk, f"equipmentmodel:{self.item.pk}", "cutout"),
                (self.editor.pk, f"equipmentmodel:{self.item.pk}", "original"),
            },
        )
        self.choose(file_id, "original")
        self.assertEqual(events.count(), 2)

    def test_details_compare_both_versions(self):
        details = self.staff.get(f"{STAFF}photos/{self.upload()}/").data
        self.assertEqual(
            (details["version"], details["recommended"], details["cutout_state"]),
            ("original", "cutout", "ready"),
        )
        self.assertIsNone(details["cutout_message"])
        self.assertEqual(set(details["guidance"]["before_upload"]), {"ar", "en"})
        for version, transparent in (("original", False), ("cutout", True)):
            copy = details["versions"][version]
            self.assertEqual((copy["width"], copy["transparent"]), (1200, transparent))
            response = self.preview(details, version)
            self.assertEqual(response["Cache-Control"], "private, no-store")
            self.assertTrue(b"".join(response.streaming_content).startswith(b"RIFF"))

    def test_a_suspect_cutout_is_explained_not_recommended_and_still_allowed(self):
        file_id = self.upload(holes=9)
        details = self.staff.get(f"{STAFF}photos/{file_id}/").data
        self.assertEqual((details["cutout_state"], details["recommended"]), ("suspect", "original"))
        self.assertEqual(set(details["cutout_message"]), {"ar", "en"})
        self.assertEqual(self.choose(file_id).status_code, 200)

    def test_only_the_catalog_team_sees_or_chooses(self):
        file_id = self.upload()
        path = f"{STAFF}photos/{file_id}/"
        details = self.staff.get(path).data
        for user, code in ((self.operator, 403), (self.customer, 403), (self.colleague, 404)):
            client = self.client_for(user)
            self.assertEqual(client.get(path).status_code, code)
            self.assertEqual(self.choose(file_id, client=client).status_code, code)
            self.assertEqual(client.post(f"{path}cutout/").status_code, code)
            self.assertEqual(self.preview(details, "cutout", client).status_code, code)
        for response in (
            self.public.get(path), self.choose(file_id, client=self.public),
            self.preview(details, "original", self.public),
        ):
            self.assertEqual(response.status_code, 401)

        # Once an item uses it, any catalog colleague may finish the work.
        self.link(file_id)
        colleague = self.client_for(self.colleague)
        theirs = colleague.get(path).data
        self.assertEqual(self.preview(theirs, "cutout", colleague).status_code, 200)
        self.assertEqual(self.preview(details, "cutout", colleague).status_code, 404)
        self.assertEqual(self.choose(file_id, client=colleague).status_code, 200)

    def test_preview_needs_its_own_fresh_reference(self):
        details = self.staff.get(f"{STAFF}photos/{self.upload()}/").data
        original = details["versions"]["original"]["preview"]["download_reference"]
        for reference in ("", "forged", original):
            response = self.preview(details, "cutout", HTTP_X_FILE_REFERENCE=reference)
            self.assertEqual(response.status_code, 404)
        with patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 301):
            self.assertEqual(self.preview(details, "cutout").status_code, 404)

    def test_the_uploaded_file_is_never_served(self):
        file_id = self.upload()
        self.link(file_id)
        source = FileObject.objects.get(public_id=file_id).source_key
        details = self.staff.get(f"{STAFF}photos/{file_id}/")
        self.assertNotIn(source, details.content.decode())
        for path in (
            f"/{source}", f"/media/{source}", f"{CATALOG}images/{file_id}/original/",
            f"{STAFF}photos/{file_id}/source/preview/",
        ):
            self.assertEqual(self.staff.get(path).status_code, 404)

    def test_a_missing_cutout_cannot_be_chosen_and_can_be_asked_for_again(self):
        with override_settings(CUTOUT_MODEL_PATH=""):
            file_id = self.upload()
            details = self.link(file_id)
            self.assertEqual(
                (details["version"], details["cutout_state"]), ("original", "unavailable")
            )
            refused = self.choose(file_id)
            self.assertEqual((refused.status_code, refused.data["code"]), (409, "cutout_not_ready"))
            again = self.staff.post(f"{STAFF}photos/{file_id}/cutout/")
            self.assertEqual(again.data["cutout_state"], "unavailable")
        with fake_process() as process, self.captureOnCommitCallbacks(execute=True):
            again = self.staff.post(f"{STAFF}photos/{file_id}/cutout/")
            self.assertEqual((again.status_code, again.data["cutout_state"]), (200, "pending"))
        self.assertEqual(process.call_count, 1)
        self.assertEqual(self.choose(file_id).status_code, 200)
        # A finished cutout is not made twice.
        self.assertEqual(
            self.staff.post(f"{STAFF}photos/{file_id}/cutout/").data["cutout_state"], "ready"
        )

    def test_an_archived_item_keeps_its_photo_and_refuses_changes(self):
        file_id = self.upload()
        self.link(file_id)
        EquipmentModel.objects.filter(pk=self.item.pk).update(status=CatalogStatus.ARCHIVED)
        FileObject.objects.update(expires_at=timezone.now() - timedelta(days=30))
        self.assertEqual(self.choose(file_id).status_code, 400)
        self.assertEqual(self.staff.post(f"{STAFF}photos/{file_id}/cutout/").status_code, 400)
        file = FileObject.objects.get(public_id=file_id)
        self.assertFalse(cleanup_file(file.pk))
        self.assertTrue(private_storage().exists(file.source_key))
        self.assertEqual(self.public.get(f"{CATALOG}images/{file_id}/large/").status_code, 404)

    def test_a_replaced_photo_is_kept_a_day_and_then_deleted_whole(self):
        old, new = self.upload(), self.upload()
        self.link(old)
        self.link(new)
        file = FileObject.objects.get(public_id=old)
        self.assertGreater(file.expires_at, timezone.now() + timedelta(hours=23))
        self.assertFalse(cleanup_file(file.pk))
        FileObject.objects.filter(pk=file.pk).update(expires_at=timezone.now())
        self.assertEqual(self.staff.get(f"{STAFF}photos/{old}/").status_code, 404)
        self.assertTrue(cleanup_file(file.pk))
        self.assertFalse(private_storage().exists(file.source_key))
        self.assertTrue(
            private_storage().exists(FileObject.objects.get(public_id=new).source_key)
        )

    def test_a_picture_from_before_has_only_its_small_copy(self):
        file_id = self.upload()
        self.link(file_id)
        CatalogPhoto.objects.all().delete()
        card = self.public.get(CATALOG).data["results"][0]["card_image"]
        self.assertEqual((card["transparent"], card["small"], card["large"]), (None, None, None))
        self.assertEqual(self.public.get(card["url"]).status_code, 200)
        self.assertEqual(self.public.get(f"{CATALOG}images/{file_id}/large/").status_code, 404)
        self.assertEqual(self.staff.get(f"{STAFF}photos/{file_id}/").status_code, 404)
        listed = self.staff.get(f"{STAFF}{self.item.pk}/").data["images"][0]
        self.assertEqual((listed["version"], listed["cutout_state"]), (None, None))

    def test_staff_list_does_not_query_per_photo(self):
        self.link(self.upload(), 0)
        with self.assertNumQueries(7):
            self.staff.get(f"{STAFF}{self.item.pk}/")
        self.link(self.upload(), 1)
        with self.assertNumQueries(7):
            self.staff.get(f"{STAFF}{self.item.pk}/")
        self.assertEqual(ModelImage.objects.count(), 2)
