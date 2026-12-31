"""Prepare the cutout of each waiting photo, one at a time on the whole server.

Nothing here can hurt an upload: the original is ready before any of this starts, and
every failure ends as a state the shop owner can read.
"""

import json
import logging
import os
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.db.models import F
from django.utils import timezone
from PIL import Image

from . import cutout_process
from .models import CatalogPhoto, FileObject
from .photos import WORKING_SIDE, is_transparent, open_photo, save_renditions
from .storage import private_storage

logger = logging.getLogger(__name__)
State = CatalogPhoto.CutoutState

# Any fixed number: it names this lock among the database's advisory locks.
CUTOUT_LOCK = 820_482_731
# One run stays inside CELERY_TASK_SOFT_TIME_LIMIT; the scanner starts the next.
RUN_SECONDS = 120
PROCESS_SECONDS = 90
MAX_ATTEMPTS = 3
MIN_FREE_MEMORY_MB = 1000
MEMORY_PATIENCE = timedelta(hours=1)
# Above either limit the cutout is shown with a warning and never recommended.
MAX_HOLES_PERCENT = 2
MAX_SOFT_EDGES_PERCENT = 12

EXIT_RESULTS = {
    cutout_process.LIBRARY_MISSING: (State.UNAVAILABLE, "library_missing"),
    cutout_process.MODEL_UNREADABLE: (State.UNAVAILABLE, "model_missing"),
    cutout_process.NOTHING_FOUND: (State.FAILED, "nothing_found"),
}


class CutoutStopped(Exception):
    """The process ended without an answer. `reason` is kept if it keeps happening."""

    def __init__(self, reason):
        self.reason = reason


def first_cutout_state(image):
    if is_transparent(image):
        return State.NOT_NEEDED, ""
    if not settings.CUTOUT_MODEL_PATH:
        return State.UNAVAILABLE, "switched_off"
    return State.PENDING, ""


@contextmanager
def only_one():
    """PostgreSQL frees the lock by itself if this worker dies."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [CUTOUT_LOCK])
        acquired = cursor.fetchone()[0]
    try:
        yield acquired
    finally:
        if acquired:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [CUTOUT_LOCK])


def prepare_waiting_cutouts():
    """Work through the queue. A second caller leaves at once: this one does its photo."""
    deadline = time.monotonic() + RUN_SECONDS
    tried = []
    with only_one() as acquired:
        while acquired and time.monotonic() < deadline:
            photo = (
                CatalogPhoto.objects.filter(cutout_state=State.PENDING)
                .exclude(pk__in=tried)
                .order_by("requested_at", "pk")
                .first()
            )
            if photo is None or not prepare_cutout(photo):
                return
            tried.append(photo.pk)


def prepare_cutout(photo):
    """Return False when the server cannot run any cutout now."""
    if not settings.CUTOUT_MODEL_PATH or not Path(settings.CUTOUT_MODEL_PATH).is_file():
        reason = "model_missing" if settings.CUTOUT_MODEL_PATH else "switched_off"
        finish(photo.pk, State.UNAVAILABLE, reason)
        return True
    if free_memory_mb() < MIN_FREE_MEMORY_MB:
        return give_up_after_an_hour(photo)
    if photo.cutout_reason:
        # The shortage is over: the next one starts a new hour for every photo.
        CatalogPhoto.objects.filter(cutout_state=State.PENDING).update(cutout_reason="")
    # Counted before the work, so a photo that kills the worker is not tried for ever.
    CatalogPhoto.objects.filter(pk=photo.pk).update(attempts=F("attempts") + 1)
    if photo.attempts >= MAX_ATTEMPTS:
        finish(photo.pk, State.FAILED, "stopped")
        return True
    try:
        with tempfile.TemporaryDirectory(prefix="rentiva-cutout-") as folder:
            run_process(photo, Path(folder))
    except CutoutStopped as stop:
        logger.warning("Cutout of photo %s stopped: %s.", photo.pk, stop.reason)
        if photo.attempts + 1 >= MAX_ATTEMPTS:
            finish(photo.pk, State.FAILED, stop.reason)
    except Exception:
        # The photo stays usable whatever went wrong, so the upload must not fail here.
        logger.exception("Cutout of photo %s failed.", photo.pk)
        if photo.attempts + 1 >= MAX_ATTEMPTS:
            finish(photo.pk, State.FAILED, "stopped")
    return True


def give_up_after_an_hour(photo):
    """Count from the first shortage, not from the upload: the queue may be long."""
    # Every waiting photo starts its hour now, including one uploaded since the last check.
    CatalogPhoto.objects.filter(cutout_state=State.PENDING).exclude(
        cutout_reason="low_memory"
    ).update(cutout_reason="low_memory", updated_at=timezone.now())
    first_shortage = photo.updated_at if photo.cutout_reason == "low_memory" else timezone.now()
    if first_shortage < timezone.now() - MEMORY_PATIENCE:
        finish(photo.pk, State.UNAVAILABLE, "low_memory")
        return True
    return False


def run_process(photo, folder):
    source, result = folder / "source.png", folder / "result.png"
    write_working_copy(photo.file, source)
    code, output = cut_out_file(source, result)
    if code in EXIT_RESULTS:
        finish(photo.pk, *EXIT_RESULTS[code])
        return
    with Image.open(result) as image:
        finish(photo.pk, *judge(output), image=image, **output)


def write_working_copy(item, path):
    """The model reads a clean copy, never the uploaded bytes."""
    from .services import read_source

    save_working_copy(open_photo(read_source(private_storage(), item)), path)


def save_working_copy(image, path):
    image.thumbnail((WORKING_SIDE, WORKING_SIDE))
    image.convert("RGB").save(path, compress_level=1)


def cut_out_file(source, result):
    """Run the model in a process that ends with this photo, and return what it said."""
    try:
        process = subprocess.run(
            [sys.executable, "-m", "apps.files.cutout_process",
             str(settings.CUTOUT_MODEL_PATH), str(source), str(result), str(os.getpid())],
            cwd=settings.BASE_DIR,
            # The keys in this process's environment are none of its business.
            env={"PATH": os.environ.get("PATH", "")},
            capture_output=True, timeout=PROCESS_SECONDS,
        )
    except subprocess.TimeoutExpired:
        raise CutoutStopped("timeout") from None
    if process.returncode in EXIT_RESULTS:
        return process.returncode, None
    if process.returncode < 0:
        # Killed from outside, which is what the kernel does when memory runs out.
        raise CutoutStopped("low_memory")
    if process.returncode:
        raise CutoutStopped("stopped")
    return 0, json.loads(process.stdout)


def judge(measured):
    if measured["holes"] > MAX_HOLES_PERCENT:
        return State.SUSPECT, "holes"
    if measured["soft_edges"] > MAX_SOFT_EDGES_PERCENT:
        return State.SUSPECT, "soft_edges"
    return State.READY, ""


@transaction.atomic
def finish(photo_id, state, reason, *, image=None, holes=None, soft_edges=None):
    file_id = CatalogPhoto.objects.filter(pk=photo_id).values_list("file_id", flat=True).first()
    # The cleaner takes the same lock, so a deleted photo never gets new files.
    if not FileObject.objects.select_for_update().filter(pk=file_id).exists():
        return
    photo = CatalogPhoto.objects.select_related("file").get(pk=photo_id)
    if photo.cutout_state != State.PENDING:
        return
    if image is not None:
        save_renditions(photo, CatalogPhoto.Version.CUTOUT, image)
    photo.cutout_state, photo.cutout_reason = state, reason
    photo.holes_percent, photo.soft_edges_percent = holes, soft_edges
    photo.save(update_fields=[
        "cutout_state", "cutout_reason", "holes_percent", "soft_edges_percent", "updated_at",
    ])


def free_memory_mb():
    """Memory a new process can take, swap included."""
    try:
        lines = Path("/proc/meminfo").read_text().splitlines()
    except OSError:
        return MIN_FREE_MEMORY_MB  # Not Linux: the process limits still apply.
    values = {name: int(value.split()[0]) for name, value in (line.split(":") for line in lines)}
    return (values["MemAvailable"] + values["SwapFree"]) // 1024
