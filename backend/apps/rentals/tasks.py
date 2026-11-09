from celery import shared_task
from django.db import transaction
from django.utils import timezone

from .models import Cart


@shared_task
def cleanup_guest_carts():
    with transaction.atomic():
        expired = list(
            Cart.objects.select_for_update(skip_locked=True)
            .filter(guest_digest__isnull=False, expires_at__lte=timezone.now())
            .order_by("expires_at", "pk")
            .values_list("pk", flat=True)[:500]
        )
        deleted, counts = Cart.objects.filter(pk__in=expired).delete()
        return counts.get("rentals.Cart", 0) if deleted else 0
