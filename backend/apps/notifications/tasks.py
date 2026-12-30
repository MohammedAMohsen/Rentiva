from celery import shared_task

from .dispatch import dispatch_delivery, reconcile_delivery


@shared_task(ignore_result=True)
def deliver(delivery_id, queue_token):
    dispatch_delivery(delivery_id, queue_token)


@shared_task(ignore_result=True)
def reconcile(delivery_id):
    reconcile_delivery(delivery_id)


@shared_task(ignore_result=True)
def send_operations_summary():
    from .staff import send_operations_summary

    send_operations_summary()


@shared_task
def forget_closed_addresses():
    from .security import forget_old_closed_addresses

    return forget_old_closed_addresses()
