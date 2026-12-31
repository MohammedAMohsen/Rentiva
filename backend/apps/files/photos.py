"""Equipment photos: the untouched upload, two sizes to show, and a cutout to choose."""

import hashlib
from io import BytesIO

from django.core.files.base import ContentFile
from PIL import Image, ImageCms

from apps.accounts.validators.image import WEBP_QUALITY, decode_upright

from .models import CatalogPhoto, PhotoRendition
from .storage import private_storage

SIDES = {PhotoRendition.Size.LARGE: 1200, PhotoRendition.Size.SMALL: 512}
# Larger than any finished copy, so nothing is enlarged from a small one.
WORKING_SIDE = 3000
# Below this share of see-through pixels the picture is an ordinary photo, such as
# a screenshot with rounded corners.
TRANSPARENT_SHARE = 0.05


def open_photo(file):
    """Decode an upload into plain RGB, or RGBA when its background is already removed."""
    image = decode_upright(file)
    if image.mode in ("RGB", "RGBA", "L", "LA"):
        # A 48-megapixel picture takes several times its size to convert.
        image.thumbnail((WORKING_SIDE, WORKING_SIDE))
    if image.mode.startswith("I"):
        # 16-bit grey: without scaling, everything but black turns white.
        image = image.convert("I").point(lambda value: value * (1 / 256)).convert("L")
    if image.has_transparency_data:
        image = with_alpha(image)
        if not is_transparent(image):
            background = Image.new("RGBA", image.size, "white")
            image = Image.alpha_composite(background, image).convert("RGB")
        return image
    return to_srgb(image)


def with_alpha(image):
    profile = image.info.get("icc_profile")
    image = image.convert("RGBA")
    colours = image.convert("RGB")
    colours.info["icc_profile"] = profile
    colours = to_srgb(colours)
    colours.putalpha(image.getchannel("A"))
    return colours


def is_transparent(image):
    if image.mode != "RGBA":
        return False
    see_through = sum(image.getchannel("A").histogram()[:128])
    return see_through >= TRANSPARENT_SHARE * image.width * image.height


def to_srgb(image):
    """Phones record wider colours. Without this the WebP copy looks faded."""
    profile = image.info.get("icc_profile")
    if profile and image.mode == "RGB":
        try:
            return ImageCms.profileToProfile(
                image, ImageCms.ImageCmsProfile(BytesIO(profile)), ImageCms.createProfile("sRGB"),
            )
        except (ImageCms.PyCMSError, OSError, ValueError, TypeError):
            pass  # A damaged profile is ignored, as it was before.
    return image if image.mode == "RGB" else image.convert("RGB")


def save_photo(item, image, source_checksum):
    """Store both sizes of the original. The caller holds the file's row lock."""
    from .cutouts import first_cutout_state

    state, reason = first_cutout_state(image)
    photo = CatalogPhoto.objects.create(
        file=item, source_checksum=source_checksum, cutout_state=state, cutout_reason=reason,
    )
    return save_renditions(photo, CatalogPhoto.Version.ORIGINAL, image)


def save_renditions(photo, version, image):
    """Return the small copy, which also stands for the file itself."""
    transparent = is_transparent(image)
    for size, copy in encode_copies(image).items():
        content = copy.pop("content")
        key = rendition_key(photo.file, version, size)
        private_storage().save(key, ContentFile(content))
        rendition = PhotoRendition.objects.create(
            photo=photo, version=version, size=size, storage_key=key, transparent=transparent,
            bytes=len(content), checksum=hashlib.sha256(content).hexdigest(), **copy,
        )
    return rendition


def encode_copies(image):
    """Encode the large copy, then the small one. This shrinks the image it is given."""
    copies = {}
    for size, side in SIDES.items():
        image.thumbnail((side, side))
        buffer = BytesIO()
        image.save(buffer, format="WEBP", quality=WEBP_QUALITY, method=4)
        copies[size.value] = {
            "content": buffer.getvalue(), "width": image.width, "height": image.height,
        }
    return copies


def rendition_key(item, version, size):
    if version == CatalogPhoto.Version.ORIGINAL and size == PhotoRendition.Size.SMALL:
        return item.storage_key
    return f"catalog-derivatives/{item.public_id}-{version}-{size}.webp"


def delete_renditions(item):
    """Every name is derived, so a copy written before a rollback goes too."""
    for version in CatalogPhoto.Version.values:
        for size in SIDES:
            private_storage().delete(rendition_key(item, version, size))
