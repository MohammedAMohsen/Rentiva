"""Putting the demo pictures back through the normal photo checks."""

import tempfile
from io import StringIO

from django.core.management import CommandError, call_command
from django.test import TestCase, TransactionTestCase, override_settings

from apps.accounts.models import StaffAccess, User
from apps.catalog.models import Brand, CatalogStatus, Category, EquipmentModel, Sector
from apps.files.models import CatalogPhoto, FileObject
from apps.files.test_photos import fake_process

from .demo_catalog import read_demo


class DemoItem:
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        media = override_settings(PRIVATE_MEDIA_ROOT=folder.name)
        media.enable()
        self.addCleanup(media.disable)
        labels = {"ar": "صوت", "en": "Audio"}
        sector = Sector.objects.create(slug="audio", labels=labels, published=True)
        self.item = EquipmentModel.objects.create(
            slug="shure-sm57", sku="SM57", sku_key="sm57", names=labels,
            category=Category.objects.create(sector=sector, slug="microphones", labels=labels),
            brand=Brand.objects.create(slug="shure", labels=labels),
            status=CatalogStatus.PUBLISHED,
        )

    def add_editor(self):
        editor = User.objects.create_user(username="demo-catalog", email="c@example.invalid")
        StaffAccess.objects.filter(user=editor).update(grants=["catalog.manage"])

    def refresh(self):
        output = StringIO()
        call_command("refresh_demo_images", stdout=output)
        return output.getvalue()


@override_settings(DEMO_MODE=True)
class DemoImageRulesTests(DemoItem, TestCase):
    def test_it_refuses_outside_a_filled_local_demo(self):
        for values, reason in (
            ({"DEMO_MODE": False}, "DEMO_MODE is off"),
            ({"CELERY_TASK_ALWAYS_EAGER": False}, "CELERY_ALWAYS_EAGER=True"),
            ({}, "Run seed_demo first"),
        ):
            with self.subTest(reason), override_settings(**values):
                with self.assertRaisesMessage(CommandError, reason):
                    self.refresh()

    def test_every_marked_example_exists(self):
        marked = [
            image["file"] for item in read_demo("catalog.json")["items"]
            for image in item["images"] if image.get("choose_cutout")
        ]
        self.assertEqual(marked, ["shure-sm57-2.jpg"])


@override_settings(DEMO_MODE=True)
class RefreshDemoImagesTests(DemoItem, TransactionTestCase):
    """Uploads finish after a commit, so these tests need real transactions."""

    def photos(self):
        return [
            link.file.photo
            for link in self.item.images.select_related("file__photo").order_by("position")
        ]

    def test_it_uploads_once_and_replaces_only_what_differs(self):
        self.add_editor()
        self.assertIn("2 changed", self.refresh())
        first, second = self.photos()
        self.assertEqual((first.cutout_state, second.version), ("not_needed", "original"))
        self.assertIn("not included", self.item.images.get(position=1).labels["en"])
        self.assertIn("0 changed", self.refresh())

        # A picture stored before originals were kept is uploaded again.
        CatalogPhoto.objects.filter(pk=first.pk).delete()
        self.assertIn("1 changed", self.refresh())
        self.assertNotEqual(self.photos()[0].file_id, first.file_id)
        self.assertEqual(FileObject.objects.count(), 3)

    def test_the_marked_cutout_is_chosen_once_the_model_is_there(self):
        self.add_editor()
        self.refresh()
        with tempfile.NamedTemporaryFile() as model, fake_process():
            with override_settings(CUTOUT_MODEL_PATH=model.name):
                self.assertIn("1 changed", self.refresh())
                self.assertIn("0 changed", self.refresh())
        self.assertEqual([photo.version for photo in self.photos()], ["original", "cutout"])

    def test_archived_equipment_is_left_alone(self):
        self.add_editor()
        EquipmentModel.objects.update(status=CatalogStatus.ARCHIVED)
        self.assertIn("0 changed", self.refresh())
