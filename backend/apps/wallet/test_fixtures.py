from datetime import date
from io import BytesIO

from django.core.files.uploadedfile import SimpleUploadedFile
from PIL import Image, ImageDraw

from apps.accounts.models import OperatingState, OperatingVersion, StaffAccess, User
from apps.files.models import FileObject
from apps.files.services import create_upload

from .services import INSTITUTION, RECEIVING_ACCOUNT


def account(name, *grants):
    user = User.objects.create_user(username=name, email=f"{name}@example.test", is_active=True)
    if grants:
        StaffAccess.objects.filter(user=user).update(grants=list(grants))
    return user


def set_operating(actor, enabled):
    version = OperatingVersion.objects.create(
        created_by=actor,
        configuration={"currency": {"code": "USD", "exponent": 2}},
        commercial_enabled=enabled,
        policy_approved=True,
    )
    OperatingState.objects.update_or_create(pk=1, defaults={"active_version": version})


def receipt(text="Test transfer", *, format="PNG", size=(300, 150), **kwargs):
    image = Image.new("RGB", size, "white")
    ImageDraw.Draw(image).text((8, 8), text, fill="black")
    buffer = BytesIO()
    image.save(buffer, format=format, **kwargs)
    return SimpleUploadedFile("fixture.upload", buffer.getvalue())


def upload_proof(owner, **kwargs):
    return create_upload(owner, receipt(**kwargs), FileObject.Purpose.TRANSFER_PROOF)


def match_values(reference="000071", amount=12500):
    return {
        "institution": INSTITUTION,
        "receiving_account": RECEIVING_ACCOUNT,
        "currency": "USD",
        "reference": reference,
        "amount_minor": amount,
        "transferred_on": date(2026, 11, 10),
    }
