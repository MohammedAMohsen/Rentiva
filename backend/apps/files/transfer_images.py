from io import BytesIO

from django.core.files.base import ContentFile
from rest_framework.exceptions import ValidationError

from apps.accounts.validators.image import decode_upright

MAX_PROOF_BYTES = 5 * 1024 * 1024


def normalize_transfer_image(source):
    try:
        image = decode_upright(source, max_pixels=20_000_000, static_only=True)
        image = image.convert(
            "RGBA" if "A" in image.getbands() or "transparency" in image.info else "RGB"
        )
        image.info.clear()
        # Preserve small characters in receipts at their original resolution.
        buffer = BytesIO()
        image.save(buffer, format="PNG")
    except (OSError, SyntaxError, ValueError):
        raise ValidationError("The file is not a readable image.") from None
    return ContentFile(buffer.getvalue(), name="proof.png")
