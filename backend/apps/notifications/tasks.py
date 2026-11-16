from celery import shared_task

from .dispatch import dispatch_delivery, reconcile_delivery


@shared_task(ignore_result=True)
def deliver(delivery_id, queue_token):
    dispatch_delivery(delivery_id, queue_token)


@shared_task(ignore_result=True)
def reconcile(delivery_id):
    reconcile_delivery(delivery_id)
