import hashlib
import os
import shutil
import urllib.request
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

MODEL_URL = (
    "https://github.com/danielgatis/rembg/releases/download/v0.0.0/isnet-general-use.onnx"
)
MODEL_SHA256 = "60920e99c45464f2ba57bee2ad08c919a52bbf852739e96947fbb4358c0d964a"


class Command(BaseCommand):
    help = "Put the background removal model (179 MB) at CUTOUT_MODEL_PATH, after checking it."
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("--from-file", type=Path, help="Copy this file instead of downloading.")

    def handle(self, *args, from_file=None, **options):
        if not settings.CUTOUT_MODEL_PATH:
            raise CommandError("Set CUTOUT_MODEL_PATH in backend/.env first.")
        target = Path(settings.CUTOUT_MODEL_PATH)
        if target.is_file() and checksum(target) == MODEL_SHA256:
            self.stdout.write(f"The model is already at {target}.")
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        # Workers never see a partial file: it takes its name only after the check.
        partial = target.with_name(target.name + ".part")
        try:
            with open_source(from_file) as source, partial.open("wb") as output:
                shutil.copyfileobj(source, output, 1024 * 1024)
            if checksum(partial) != MODEL_SHA256:
                raise CommandError("This is not the expected model. Nothing was installed.")
            os.replace(partial, target)
        except OSError as error:
            raise CommandError(f"The model could not be fetched: {error}") from error
        finally:
            partial.unlink(missing_ok=True)
        self.stdout.write(f"The model is ready at {target}.")


def open_source(from_file):
    return from_file.open("rb") if from_file else urllib.request.urlopen(MODEL_URL, timeout=60)


def checksum(path):
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()
