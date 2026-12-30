"""Validation and normalisation for every picture the site accepts.

What reaches storage is never the file the user sent: it is re-read,
straightened, capped and re-encoded as WebP. A 4 MB phone photograph becomes
~100 KB, storage gets one format, and the EXIF — which carries GPS
coordinates — is dropped.
"""

import os
import struct
from io import BytesIO

from django.core.files.base import ContentFile
from django.utils.translation import gettext as _
from PIL import Image, ImageOps, UnidentifiedImageError
from PIL.Image import DecompressionBombError
from rest_framework import serializers

# DATA_UPLOAD_MAX_MEMORY_SIZE does not count multipart files, so this check and
# client_max_body_size in deploy/nginx/ are the two limits on a picture.
MAX_UPLOAD_SIZE = 10 * 1024 * 1024
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}

# What Pillow may decode. Pillow picks its decoder from the bytes, not the
# name, so without this a BMP or TIFF called photo.png sailed through — and
# an EPS made Pillow shell out to Ghostscript, which has a long history of
# remote-code-execution bugs.
ALLOWED_FORMATS = ["JPEG", "PNG", "WEBP"]

# Bytes on disk is the wrong number: a 13000x13000 flat-colour PNG is a few
# hundred kilobytes compressed and hundreds of megabytes decoded — a
# "decompression bomb" measured at 382 MB of RAM from a 308 KB upload. The
# pixel count is what must be capped, before the decode. 50 megapixels is
# ~8660x5770, larger than any phone or camera a visitor will upload.
MAX_IMAGE_PIXELS = 50_000_000

# Longest side a stored picture may have, per use. Raising these costs
# storage and load time.
COVER_MAX_SIDE = 1600
BODY_IMAGE_MAX_SIDE = 1600
WEBP_QUALITY = 82


def _check(file, label):
    if file.size > MAX_UPLOAD_SIZE:
        raise serializers.ValidationError(f"{label} size must not exceed 10 MB.")
    extension = os.path.splitext(file.name)[1].lower()
    if extension not in ALLOWED_EXTENSIONS:
        raise serializers.ValidationError("Unsupported image format.")
    # The extension is only what the client typed; `shrink` is the real gate.


def decode_image(file, *, max_pixels=None, static_only=False):
    if max_pixels is None:
        max_pixels = MAX_IMAGE_PIXELS
    try:
        # open() reads the header only, so the dimensions are known before a
        # single pixel is decoded — the ceiling must be checked while cheap.
        image = Image.open(file, formats=ALLOWED_FORMATS)
        if image.width * image.height > max_pixels:
            raise serializers.ValidationError(
                _("The image dimensions are too large. Maximum {count} megapixels.").format(
                    count=max_pixels // 1_000_000
                )
            )
        if static_only and getattr(image, "is_animated", False):
            raise serializers.ValidationError("Animated images are not accepted.")
        image.load()
    except DecompressionBombError:
        # Pillow's own ceiling, hit before ours on some formats. It is not an
        # OSError, so it escaped as an attacker-triggered 500.
        raise serializers.ValidationError("The image dimensions are too large.") from None
    except (UnidentifiedImageError, OSError):
        raise serializers.ValidationError("The file is not a readable image.") from None
    return image


def decode_upright(file, **limits):
    """Decode, then apply the orientation the phone recorded.

    Pillow reports damaged metadata with several exception types, some of them
    only here. One that escapes leaves the upload pending, and the scanner then
    retries it every minute.
    """
    try:
        return ImageOps.exif_transpose(decode_image(file, **limits))
    except (OSError, SyntaxError, ValueError, TypeError, struct.error):
        raise serializers.ValidationError("The file is not a readable image.") from None


def shrink(file, max_side):
    """Return `file` straightened, no larger than `max_side`, as WebP."""
    image = decode_upright(file)
    # WebP keeps transparency, so only exotic modes (CMYK, palettes) convert.
    if image.mode not in ("RGB", "RGBA"):
        image = image.convert("RGBA" if "A" in image.mode else "RGB")
    image.thumbnail((max_side, max_side))

    buffer = BytesIO()
    image.save(buffer, format="WEBP", quality=WEBP_QUALITY, method=4)

    stem = os.path.splitext(os.path.basename(file.name))[0][:60] or "image"
    return ContentFile(buffer.getvalue(), name=f"{stem}.webp")


def validate_cover(file):
    """A wide header picture — a post's cover, a profile banner."""
    if not file:
        return file
    _check(file, "Cover")
    return shrink(file, COVER_MAX_SIDE)


def validate_body_image(file):
    """A picture inside written content — what a rich-text editor uploads."""
    _check(file, "Image")
    return shrink(file, BODY_IMAGE_MAX_SIDE)
