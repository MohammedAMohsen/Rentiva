from celery import shared_task

from .search_misses import purge_search_misses


@shared_task
def forget_old_searches():
    return purge_search_misses()
