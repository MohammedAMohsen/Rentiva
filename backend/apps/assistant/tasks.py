from celery import shared_task

from .retention import expire_and_purge


@shared_task(ignore_result=True)
def purge_assistant_data():
    expire_and_purge()
