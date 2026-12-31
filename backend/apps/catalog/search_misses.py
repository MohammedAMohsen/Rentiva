"""Searches that found nothing or only a guess, so the team can add the missing names."""

import logging
import re
from datetime import timedelta

from django.db import DatabaseError, connection, transaction
from django.db.models import F
from django.shortcuts import get_object_or_404
from django.utils import timezone

from apps.accounts.access import lock_access

from .models import SearchMiss
from .queries import fold
from .services import record_change

logger = logging.getLogger(__name__)

KEEP_DAYS = 90
MAX_PHRASES = 2000
# An empty answer to these can come from the filter, not from a missing name.
NARROWING = (
    "sector", "category", "brand", "tag", "spec_key", "price_min", "price_max", "available_only",
)
# A phone number typed in the wrong field. Model numbers have fewer digits.
PRIVATE_DIGITS = 7
MAIL_WORDS = re.compile(r"@|\b(gmail|hotmail|outlook|yahoo|icloud)\b")


def is_private(key):
    return bool(MAIL_WORDS.search(key)) or sum(map(str.isdigit, key)) >= PRIVATE_DIGITS


def note_search(filters, quality):
    """Count a search the catalog did not answer. A failure here never fails the search."""
    if quality not in SearchMiss.Quality.values or any(
        filters.get(name, False) is not False for name in NARROWING
    ):
        return
    phrase = " ".join(filters["q"].split())
    key = fold(phrase)
    if len(key) < 2 or is_private(key):
        return
    try:
        with transaction.atomic():
            with connection.cursor() as cursor:
                # The visitor must not wait for another request to count the same words.
                cursor.execute("SET LOCAL lock_timeout = '100ms'")
            count_phrase(key, phrase, quality)
    except DatabaseError:
        logger.warning("A search without results could not be counted.")


def count_phrase(key, phrase, quality):
    now = timezone.now()
    if SearchMiss.objects.filter(key=key).update(
        count=F("count") + 1, quality=quality, last_searched_at=now
    ):
        return
    if SearchMiss.objects.count() >= MAX_PHRASES:
        # Words asked once make room first, so a flood cannot push out the common ones.
        rarest = SearchMiss.objects.order_by("count", "last_searched_at", "pk")[:1]
        SearchMiss.objects.filter(pk__in=list(rarest.values_list("pk", flat=True))).delete()
    SearchMiss.objects.bulk_create(
        [SearchMiss(key=key, phrase=phrase, quality=quality, last_searched_at=now)],
        update_conflicts=True,
        unique_fields=["key"],
        update_fields=["last_searched_at"],
    )


@transaction.atomic
def dismiss_miss(actor, pk):
    """Take a handled phrase off the list. Searched again without a result, it returns."""
    lock_access(actor, "catalog.manage")
    miss = get_object_or_404(SearchMiss.objects.select_for_update(), pk=pk)
    record_change(actor, "catalog.search_miss_dismissed", miss, count=miss.count)
    miss.delete()


def purge_search_misses():
    old = timezone.now() - timedelta(days=KEEP_DAYS)
    deleted, _ = SearchMiss.objects.filter(last_searched_at__lt=old).delete()
    return deleted
