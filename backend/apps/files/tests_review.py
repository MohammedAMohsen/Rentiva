import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.db import transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User

from .models import FileObject
from .services import create_upload, process_file
from .storage import private_storage
from .tasks import cleanup_private_files
from .tests import image_upload


class ReviewFileFailureTests(TransactionTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.override = override_settings(PRIVATE_MEDIA_ROOT=self.directory.name)
        self.override.enable()
        self.addCleanup(self.override.disable)
        self.owner = User.objects.create_user(username="reviewer", email="reviewer@example.test")

    def test_rolled_back_upload_is_removed_after_grace(self):
        with patch("apps.files.tasks.enqueue_file") as enqueue:
            with self.assertRaises(RuntimeError):
                with transaction.atomic():
                    create_upload(self.owner, image_upload(), "avatar")
                    raise RuntimeError("The enclosing operation rolled back")
        self.assertFalse(FileObject.objects.exists())
        enqueue.assert_not_called()
        expired = timezone.now().timestamp() - 2 * 86400
        for path in Path(self.directory.name).rglob("*"):
            if path.is_file():
                os.utime(path, (expired, expired))
        cleanup_private_files()
        files = [path for path in Path(self.directory.name).rglob("*") if path.is_file()]
        self.assertEqual(files, [], "Rolled-back raw uploads have no row for the cleaner to find")

    def test_transient_source_read_error_remains_retryable(self):
        with patch("apps.files.tasks.enqueue_file"):
            item = create_upload(self.owner, image_upload(), "avatar")
        storage = private_storage()
        original = storage.open(item.source_key, "rb")
        with patch.object(
            original.file, "read", side_effect=OSError("Temporary local read failure"),
        ):
            with patch.object(storage, "open", return_value=original):
                with patch("apps.files.services.private_storage", return_value=storage):
                    with self.assertRaises(OSError):
                        process_file(item.pk)
        item.refresh_from_db()
        self.assertEqual(item.state, FileObject.State.PENDING)
        process_file(item.pk)
        item.refresh_from_db()
        self.assertEqual(item.state, FileObject.State.READY)
