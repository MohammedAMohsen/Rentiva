"""A picture Pillow cannot parse must end as rejected, never stay pending."""

import struct
import tempfile
import zlib
from io import BytesIO

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from PIL import Image
from rest_framework.test import APIClient

from apps.accounts.models import User

from .models import FileObject


def chunk(kind, data):
    checksum = struct.pack(">I", zlib.crc32(kind + data))
    return struct.pack(">I", len(data)) + kind + data + checksum


def png_with(extra):
    """A valid 8x8 PNG with one more chunk right after its header."""
    buffer = BytesIO()
    Image.new("RGB", (8, 8)).save(buffer, "PNG")
    data = buffer.getvalue()
    return data[:33] + extra + data[33:]


MALFORMED = {
    # 3 MB of text in a few kilobytes: Pillow refuses it with a ValueError.
    "text bomb": png_with(chunk(b"zTXt", b"k\0\0" + zlib.compress(b"a" * 3_000_000))),
    "short chunk": png_with(chunk(b"pHYs", b"\0")),
    # Raised as a SyntaxError, and only while reading the orientation.
    "broken EXIF": png_with(chunk(b"eXIf", b"zz")),
}


@override_settings(DEMO_MODE=True)
class MalformedImageTests(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        override = override_settings(PRIVATE_MEDIA_ROOT=directory.name)
        override.enable()
        self.addCleanup(override.disable)
        self.client = APIClient(raise_request_exception=False)
        self.client.force_authenticate(
            User.objects.create_user(username="owner", email="owner@example.test")
        )

    def test_every_purpose_rejects_a_malformed_picture(self):
        for purpose in ("avatar", "transfer_proof"):
            for name, data in MALFORMED.items():
                with self.subTest(purpose=purpose, name=name):
                    cache.clear()
                    with self.captureOnCommitCallbacks(execute=True):
                        self.client.post(
                            "/api/v1/files/",
                            {"purpose": purpose, "file": SimpleUploadedFile("a.png", data)},
                            format="multipart",
                        )
                    item = FileObject.objects.order_by("-pk").first()
                    self.assertEqual((item.state, item.error_code), ("rejected", "file_invalid"))
