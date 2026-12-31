"""An equipment photo keeps its original, gets two sizes, and may get a cutout."""

import json
import subprocess
import sys
import tempfile
import time
from datetime import timedelta
from io import BytesIO, StringIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management import CommandError, call_command
from django.db import IntegrityError, connections, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase, override_settings
from django.utils import timezone
from PIL import Image, ImageCms, ImageDraw

from apps.accounts.models import StaffAccess, User

from . import cutout_process, cutouts
from .models import CatalogPhoto, FileObject, PhotoRendition
from .photos import open_photo
from .services import cleanup_file, create_upload, process_file
from .storage import private_storage

State = CatalogPhoto.CutoutState


def picture(size=(1600, 1200), *, mode="RGB", color="red", format="JPEG", **options):
    buffer = BytesIO()
    Image.new(mode, size, color).save(buffer, format=format, **options)
    return ContentFile(buffer.getvalue(), name="photo.upload")


def cut_picture():
    """What the model process leaves behind: an item on the shared transparent canvas."""
    canvas = Image.new("RGBA", (1200, 900))
    canvas.paste((10, 20, 30, 255), (300, 200, 900, 700))
    return canvas


def fake_process(*, holes=0.0, soft_edges=1.0):
    def run(source, result):
        with Image.open(source) as image:
            image.load()
        cut_picture().save(result)
        return 0, {"holes": holes, "soft_edges": soft_edges}

    return patch("apps.files.cutouts.cut_out_file", side_effect=run)


class PhotoCase:
    """A private folder, a catalog editor, and a model file that is only a name."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.model = Path(folder.name) / "model.onnx"
        self.model.write_bytes(b"not a model")
        change = override_settings(
            PRIVATE_MEDIA_ROOT=folder.name, CUTOUT_MODEL_PATH=str(self.model),
        )
        change.enable()
        self.addCleanup(change.disable)
        self.editor = User.objects.create_user(username="editor", email="editor@example.test")
        StaffAccess.objects.filter(user=self.editor).update(grants=["catalog.manage"])

    def stored(self, key):
        with private_storage().open(key, "rb") as handle:
            return handle.read()


class PhotoProcessingTests(PhotoCase, TestCase):
    def upload(self, file=None):
        with self.captureOnCommitCallbacks(execute=True):
            item = create_upload(self.editor, file or picture(), "catalog_image")
        item.refresh_from_db()
        return item

    def test_both_sizes_are_ready_and_the_upload_is_kept_untouched(self):
        exif = Image.Exif()
        exif[274], exif[315] = 6, "Private camera owner"
        source = picture(exif=exif)
        with override_settings(CUTOUT_MODEL_PATH=""):
            item = self.upload(source)
        self.assertEqual(item.state, "ready")
        self.assertTrue(item.source_key.startswith("catalog-originals/"))
        source.seek(0)
        self.assertEqual(self.stored(item.source_key), source.read())
        copies = {copy.size: copy for copy in item.photo.renditions.all()}
        self.assertEqual((copies["large"].width, copies["large"].height), (900, 1200))
        self.assertEqual((copies["small"].width, copies["small"].height), (384, 512))
        self.assertEqual(copies["small"].checksum, item.checksum)
        for copy in copies.values():
            self.assertFalse(copy.transparent)
            with Image.open(BytesIO(self.stored(copy.storage_key))) as image:
                self.assertEqual((image.format, image.size), ("WEBP", (copy.width, copy.height)))
                self.assertFalse(image.getexif())
        self.assertEqual(
            (item.photo.cutout_state, item.photo.cutout_reason), ("unavailable", "switched_off")
        )

    def test_a_small_photo_is_never_enlarged(self):
        item = self.upload(picture((300, 200)))
        self.assertEqual(
            {(copy.width, copy.height) for copy in item.photo.renditions.filter(
                version="original")},
            {(300, 200)},
        )

    def test_a_picture_without_background_needs_no_cutout(self):
        buffer = BytesIO()
        cut_picture().save(buffer, format="PNG")
        with fake_process() as process:
            item = self.upload(ContentFile(buffer.getvalue(), name="cut.png"))
        process.assert_not_called()
        self.assertEqual(item.photo.cutout_state, State.NOT_NEEDED)
        self.assertTrue(all(copy.transparent for copy in item.photo.renditions.all()))

    def test_a_few_clear_pixels_do_not_make_a_photo_transparent(self):
        image = Image.new("RGBA", (400, 400), "red")
        image.paste((0, 0, 0, 0), (0, 0, 20, 20))
        buffer = BytesIO()
        image.save(buffer, format="PNG")
        opened = open_photo(ContentFile(buffer.getvalue(), name="screen.png"))
        self.assertEqual(opened.mode, "RGB")
        self.assertEqual(opened.getpixel((5, 5)), (255, 255, 255))

    def test_a_palette_picture_keeps_its_transparency(self):
        image = Image.new("P", (100, 100), 0)
        image.putpalette([0, 0, 0, 255, 0, 0])
        image.paste(1, (25, 25, 75, 75))
        buffer = BytesIO()
        image.save(buffer, format="PNG", transparency=0)
        self.assertEqual(open_photo(ContentFile(buffer.getvalue(), name="p.png")).mode, "RGBA")

    def test_colour_profile_is_applied_and_a_damaged_one_is_ignored(self):
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        for value in (profile, b"damaged profile"):
            opened = open_photo(picture((64, 64), icc_profile=value))
            self.assertEqual(opened.mode, "RGB")
            self.assertGreater(opened.getpixel((30, 30))[0], 245)

    def test_a_profile_is_applied_to_a_picture_without_background_too(self):
        def swap(image, *args):
            red, green, blue = image.split()
            return Image.merge("RGB", (blue, green, red))

        image = Image.new("RGBA", (100, 100), (200, 10, 20, 255))
        image.paste((0, 0, 0, 0), (0, 0, 100, 50))
        profile = ImageCms.ImageCmsProfile(ImageCms.createProfile("sRGB")).tobytes()
        buffer = BytesIO()
        image.save(buffer, format="PNG", icc_profile=profile)
        with patch("apps.files.photos.ImageCms.profileToProfile", side_effect=swap):
            opened = open_photo(ContentFile(buffer.getvalue(), name="cut.png"))
        self.assertEqual(opened.getpixel((50, 80)), (20, 10, 200, 255))
        self.assertEqual(opened.getpixel((50, 10))[3], 0)

    def test_sixteen_bit_grey_is_not_washed_out(self):
        buffer = BytesIO()
        Image.new("I;16", (40, 40), 30000).save(buffer, format="PNG")
        opened = open_photo(ContentFile(buffer.getvalue(), name="grey.png"))
        self.assertAlmostEqual(opened.getpixel((5, 5))[0], 117, delta=2)

    def test_a_good_cutout_waits_for_a_choice(self):
        with fake_process():
            item = self.upload()
        photo = item.photo
        self.assertEqual((photo.cutout_state, photo.version), ("ready", "original"))
        cutout = photo.renditions.filter(version="cutout")
        self.assertEqual(
            {(copy.size, copy.width, copy.height, copy.transparent) for copy in cutout},
            {("large", 1200, 900, True), ("small", 512, 384, True)},
        )

    def test_holes_and_soft_edges_warn_without_hiding_the_cutout(self):
        for measured, reason in (({"holes": 2.5}, "holes"), ({"soft_edges": 13}, "soft_edges")):
            with self.subTest(reason=reason), fake_process(**measured):
                photo = self.upload().photo
                self.assertEqual((photo.cutout_state, photo.cutout_reason), ("suspect", reason))
                self.assertEqual(photo.renditions.filter(version="cutout").count(), 2)

    def test_every_failure_leaves_the_original_ready(self):
        answers = {
            cutout_process.LIBRARY_MISSING: ("unavailable", "library_missing"),
            cutout_process.MODEL_UNREADABLE: ("unavailable", "model_missing"),
            cutout_process.NOTHING_FOUND: ("failed", "nothing_found"),
        }
        for code, expected in answers.items():
            with self.subTest(code=code), patch(
                "apps.files.cutouts.cut_out_file", return_value=(code, None)
            ):
                item = self.upload()
                self.assertEqual(item.state, "ready")
                self.assertEqual((item.photo.cutout_state, item.photo.cutout_reason), expected)
                self.assertEqual(item.photo.renditions.count(), 2)

    def test_a_stopped_process_is_tried_three_times(self):
        for error, reason in (
            (cutouts.CutoutStopped("timeout"), "timeout"),
            (OSError("disk full"), "stopped"),
        ):
            with self.subTest(reason=reason), patch(
                "apps.files.cutouts.cut_out_file", side_effect=error
            ) as process:
                item = self.upload()
                self.assertEqual((item.state, item.photo.cutout_state), ("ready", "pending"))
                cutouts.prepare_waiting_cutouts()
                cutouts.prepare_waiting_cutouts()
                self.assertEqual(process.call_count, 3)
                item.photo.refresh_from_db()
                self.assertEqual(
                    (item.photo.cutout_state, item.photo.cutout_reason), ("failed", reason)
                )
                cutouts.prepare_waiting_cutouts()
                self.assertEqual(process.call_count, 3)

    def test_low_memory_postpones_then_gives_up_after_an_hour(self):
        with patch("apps.files.cutouts.free_memory_mb", return_value=400), fake_process() as run:
            item = self.upload()
            self.assertEqual(item.photo.cutout_state, State.PENDING)
            # A long wait in the queue does not count, only the shortage itself.
            CatalogPhoto.objects.update(requested_at=timezone.now() - timedelta(days=1))
            cutouts.prepare_waiting_cutouts()
            item.photo.refresh_from_db()
            self.assertEqual(item.photo.cutout_state, State.PENDING)
            CatalogPhoto.objects.update(updated_at=timezone.now() - timedelta(minutes=61))
            cutouts.prepare_waiting_cutouts()
            run.assert_not_called()
        item.photo.refresh_from_db()
        self.assertEqual(
            (item.photo.cutout_state, item.photo.cutout_reason), ("unavailable", "low_memory")
        )

    def test_a_cutout_after_a_shortage_keeps_no_reason(self):
        with fake_process():
            with patch("apps.files.cutouts.free_memory_mb", return_value=400):
                item = self.upload()
            cutouts.prepare_waiting_cutouts()
        item.photo.refresh_from_db()
        self.assertEqual((item.photo.cutout_state, item.photo.cutout_reason), ("ready", ""))

    def test_each_shortage_starts_its_own_hour(self):
        hour_ago = timezone.now() - timedelta(minutes=61)
        with patch("apps.files.cutouts.free_memory_mb", return_value=400):
            first, second = self.upload(), self.upload()
        CatalogPhoto.objects.update(updated_at=hour_ago)
        # Memory returns for one photo, then runs out again.
        with fake_process(), patch(
            "apps.files.cutouts.free_memory_mb", side_effect=[4000, 400]
        ):
            cutouts.prepare_waiting_cutouts()
        states = {photo.file_id: photo.cutout_state for photo in CatalogPhoto.objects.all()}
        self.assertEqual(states, {first.pk: "ready", second.pk: "pending"})

        # A photo that arrives late gets its hour from the next check, not after the others.
        with patch("apps.files.cutouts.free_memory_mb", return_value=400):
            late = self.upload_waiting()
            cutouts.prepare_waiting_cutouts()
        self.assertEqual(CatalogPhoto.objects.get(file=late).cutout_reason, "low_memory")

    def test_a_missing_model_file_is_reported(self):
        self.model.unlink()
        self.assertEqual(self.upload().photo.cutout_reason, "model_missing")

    def test_broker_failure_leaves_the_cutout_for_the_scanner(self):
        from kombu.exceptions import OperationalError

        with patch("apps.files.tasks.prepare_cutouts.delay", side_effect=OperationalError):
            item = self.upload()
        self.assertEqual((item.state, item.photo.cutout_state), ("ready", "pending"))
        with fake_process():
            cutouts.prepare_waiting_cutouts()
        item.photo.refresh_from_db()
        self.assertEqual(item.photo.cutout_state, State.READY)

    def test_unused_photo_is_deleted_with_every_copy_and_its_original(self):
        with fake_process():
            item = self.upload()
        FileObject.objects.filter(pk=item.pk).update(expires_at=timezone.now())
        self.assertTrue(cleanup_file(item.pk))
        self.assertFalse(CatalogPhoto.objects.exists())
        root = Path(private_storage().location)
        left = [path for path in root.rglob("*") if path.is_file() and path != self.model]
        self.assertEqual(left, [])

    def test_a_photo_deleted_during_the_work_gets_no_new_files(self):
        item = self.upload_waiting()

        def delete_then_answer(source, result):
            FileObject.objects.filter(pk=item.pk).update(expires_at=timezone.now())
            self.assertTrue(cleanup_file(item.pk))
            cut_picture().save(result)
            return 0, {"holes": 0, "soft_edges": 0}

        with patch("apps.files.cutouts.cut_out_file", side_effect=delete_then_answer):
            cutouts.prepare_waiting_cutouts()
        self.assertFalse(PhotoRendition.objects.exists())
        self.assertFalse(private_storage().exists(
            f"catalog-derivatives/{item.public_id}-cutout-large.webp"
        ))

    def upload_waiting(self):
        with patch("apps.files.tasks.enqueue_cutouts"):
            return self.upload()

    def test_processing_twice_changes_nothing(self):
        item = self.upload_waiting()
        process_file(item.pk)
        self.assertEqual(PhotoRendition.objects.count(), 2)

    def test_the_database_refuses_a_cutout_that_does_not_exist(self):
        item = self.upload_waiting()
        with self.assertRaises(IntegrityError), transaction.atomic():
            CatalogPhoto.objects.filter(file=item).update(version="cutout")


class OneCutoutAtATimeTests(PhotoCase, TransactionTestCase):
    def test_a_second_worker_leaves_while_the_first_is_busy(self):
        from concurrent.futures import ThreadPoolExecutor

        with patch("apps.files.tasks.enqueue_cutouts"):
            create_upload(self.editor, picture(), "catalog_image")

        def second_worker():
            try:
                cutouts.prepare_waiting_cutouts()
            finally:
                connections.close_all()

        calls = []

        def run(source, result):
            calls.append(source)
            if len(calls) == 1:
                with ThreadPoolExecutor(max_workers=1) as pool:
                    pool.submit(second_worker).result(timeout=10)
            cut_picture().save(result)
            return 0, {"holes": 0, "soft_edges": 0}

        with patch("apps.files.cutouts.cut_out_file", side_effect=run):
            cutouts.prepare_waiting_cutouts()
        self.assertEqual(len(calls), 1)
        self.assertEqual(CatalogPhoto.objects.get().cutout_state, State.READY)
        with cutouts.only_one() as acquired:
            self.assertTrue(acquired)


class FakeSession:
    """Answers like the model: a bright square where the item is."""

    def __init__(self, mask):
        self.mask = mask

    def get_inputs(self):
        return [type("Input", (), {"name": "image"})]

    def run(self, _, inputs):
        assert inputs["image"].shape == (1, 3, 1024, 1024)
        return [self.mask[None, None].astype("float32")]


class CutoutProcessTests(SimpleTestCase):
    def test_the_item_is_centred_and_its_colour_is_kept(self):
        mask = np.zeros((1024, 1024))
        mask[100:500, 100:500] = 1
        image = Image.new("RGB", (2000, 1500), (12, 140, 200))
        canvas = cutout_process.place(cutout_process.cut_out(FakeSession(mask), image))
        self.assertEqual((canvas.size, canvas.mode), ((1200, 900), "RGBA"))
        self.assertEqual(canvas.getpixel((600, 450)), (12, 140, 200, 255))
        self.assertEqual(canvas.getpixel((5, 5))[3], 0)
        left, top, right, bottom = canvas.getchannel("A").getbbox()
        self.assertAlmostEqual((left + right) / 2, 600, delta=2)
        self.assertAlmostEqual((top + bottom) / 2, 450, delta=2)

    def test_no_item_and_no_background_are_both_nothing_found(self):
        image = Image.new("RGB", (100, 100))
        full = np.ones((1024, 1024))
        full[0, 0] = 0
        for mask in (np.zeros((1024, 1024)), full):
            self.assertIsNone(cutout_process.cut_out(FakeSession(mask), image))

    def test_enclosed_gaps_count_as_holes_and_open_ones_do_not(self):
        canvas = Image.new("RGBA", (1200, 900))
        draw = ImageDraw.Draw(canvas)
        draw.rectangle((300, 200, 899, 699), fill="black")
        self.assertEqual(cutout_process.measure(canvas), (0, 0))
        draw.rectangle((400, 300, 499, 399), fill=(0, 0, 0, 0))
        holes, _ = cutout_process.measure(canvas)
        self.assertAlmostEqual(holes, 3.33, delta=0.3)
        draw.rectangle((400, 0, 499, 399), fill=(0, 0, 0, 0))
        self.assertEqual(cutout_process.measure(canvas)[0], 0)

    def test_an_unreadable_model_ends_the_real_process_cleanly(self):
        with tempfile.TemporaryDirectory() as folder:
            model, source = Path(folder) / "model.onnx", Path(folder) / "source.png"
            model.write_bytes(b"not a model")
            Image.new("RGB", (20, 20)).save(source)
            with override_settings(CUTOUT_MODEL_PATH=str(model)):
                code, output = cutouts.cut_out_file(source, Path(folder) / "result.png")
        self.assertEqual((code, output), (cutout_process.MODEL_UNREADABLE, None))

    def test_a_kill_a_crash_and_a_timeout_are_told_apart(self):
        done = subprocess.CompletedProcess
        for outcome, reason in (
            ({"return_value": done([], -9)}, "low_memory"),
            ({"return_value": done([], 1)}, "stopped"),
            ({"side_effect": subprocess.TimeoutExpired([], 90)}, "timeout"),
        ):
            with self.subTest(reason=reason), patch(
                "apps.files.cutouts.subprocess.run", **outcome
            ):
                with self.assertRaises(cutouts.CutoutStopped) as stopped:
                    cutouts.cut_out_file("source", "result")
                self.assertEqual(stopped.exception.reason, reason)

    def test_the_process_ends_with_the_worker_that_started_it(self):
        # The parent starts a child that has done the real setup, then is killed.
        child = (
            "import time; from apps.files import cutout_process as c;"
            "c.yield_to_other_programs(); print('up', flush=True); time.sleep(60)"
        )
        parent = (
            "import subprocess, sys;"
            f"p = subprocess.Popen([sys.executable, '-c', {child!r}]);"
            "print(p.pid, flush=True); p.wait()"
        )
        worker = subprocess.Popen(
            [sys.executable, "-c", parent], cwd=settings.BASE_DIR, stdout=subprocess.PIPE,
        )
        self.addCleanup(worker.stdout.close)
        pid = int(worker.stdout.readline())
        self.assertEqual(worker.stdout.readline(), b"up\n")
        worker.kill()
        worker.wait()
        status = Path(f"/proc/{pid}/stat")
        for _ in range(50):
            if not status.exists() or " Z " in status.read_text():
                return
            time.sleep(0.1)
        self.fail("The model process outlived its worker.")

    def test_a_process_whose_worker_is_already_gone_does_nothing(self):
        done = subprocess.run(
            [sys.executable, "-m", "apps.files.cutout_process", "model", "source", "result", "1"],
            cwd=settings.BASE_DIR, capture_output=True,
        )
        self.assertEqual((done.returncode, done.stdout), (1, b""))

    def test_the_process_does_not_receive_our_keys(self):
        answer = subprocess.CompletedProcess([], 0, stdout=json.dumps({"holes": 0}))
        with patch("apps.files.cutouts.subprocess.run", return_value=answer) as run:
            cutouts.cut_out_file("source", "result")
        self.assertEqual(set(run.call_args.kwargs["env"]), {"PATH"})


class FetchModelTests(SimpleTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.source = Path(folder.name) / "download"
        self.source.write_bytes(b"model bytes")
        self.target = Path(folder.name) / "models" / "model.onnx"

    def fetch(self, **options):
        with override_settings(CUTOUT_MODEL_PATH=str(self.target)):
            call_command(
                "fetch_cutout_model", from_file=self.source, stdout=StringIO(), **options
            )

    def test_only_the_expected_bytes_are_installed(self):
        with self.assertRaisesMessage(CommandError, "not the expected model"):
            self.fetch()
        self.assertEqual(list(self.target.parent.iterdir()), [])
        with patch(
            "apps.files.management.commands.fetch_cutout_model.MODEL_SHA256",
            "a5fb12fe67f1fcbab7dcc6a0c1c6ff1ce1b55b0f94ce7dc6a4a6b0fb61df8f0e",
        ), patch(
            "apps.files.management.commands.fetch_cutout_model.checksum",
            return_value="a5fb12fe67f1fcbab7dcc6a0c1c6ff1ce1b55b0f94ce7dc6a4a6b0fb61df8f0e",
        ):
            self.fetch()
            self.assertEqual(self.target.read_bytes(), b"model bytes")
            self.source.unlink()
            self.fetch()  # Already there: nothing is read again.

    def test_it_asks_for_a_place_first(self):
        with self.assertRaisesMessage(CommandError, "CUTOUT_MODEL_PATH"):
            call_command("fetch_cutout_model")
