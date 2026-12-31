import logging

from celery import shared_task
from django.utils import timezone
from kombu.exceptions import OperationalError

from .cutouts import prepare_waiting_cutouts
from .models import FileObject
from .services import cleanup_file, process_file

logger = logging.getLogger(__name__)


@shared_task(autoretry_for=(OSError,), retry_backoff=10, max_retries=3)
def process_private_file(file_id):
    process_file(file_id)


def enqueue_file(file_id):
    try:
        process_private_file.delay(file_id)
    except (OperationalError, OSError):
        # Pending rows are recoverable by the scanner/management command.
        logger.warning("Private file %s remains pending after broker failure.", file_id)


@shared_task
def prepare_cutouts():
    prepare_waiting_cutouts()


def enqueue_cutouts():
    try:
        prepare_cutouts.delay()
    except (OperationalError, OSError):
        logger.warning("Photo cutouts wait for the scanner after a broker failure.")


@shared_task
def resume_pending_files():
    for file_id in (
        FileObject.objects.filter(
            state=FileObject.State.PENDING,
            expires_at__gt=timezone.now(),
        )
        .values_list("pk", flat=True)
        .iterator()
    ):
        enqueue_file(file_id)


@shared_task
def cleanup_private_files():
    removed = 0
    for file_id in (
        FileObject.objects.filter(
            expires_at__lte=timezone.now(),
            purpose__in=FileObject.Purpose.values,
        )
        .exclude(state=FileObject.State.PURGED)
        .values_list("pk", flat=True)
        .iterator()
    ):
        removed += cleanup_file(file_id)
    return removed
