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
LOCK_WAIT = "100ms"
MAX_PHRASES = 2000
# An empty answer to these can come from the filter, not from a missing name.
NARROWING = (
    "sector", "category", "brand", "tag", "spec_key", "price_min", "price_max", "available_only",
)
# The usual forms of a mail address or a phone number typed in the wrong field. A phone
# number is seven digits with nothing but separators between them: "70-200mm f2.8" is a lens.
PRIVATE_TEXT = re.compile(
    r"@|[(\[]\s*at\s*[)\]]|gmail|hotmail|outlook|yahoo|icloud|protonmail"
    r"|\.(com|net|org|edu|gov|info|io|me|co|ps)\b"
    r"|\b0[0-9]{5}|[0-9]([\s().+-]*[0-9]){6}"
)
# One new phrase is added at a time, or two requests would both see room for theirs.
NEW_PHRASE_LOCK = 0x52454E54


def is_private(key):
    return bool(PRIVATE_TEXT.search(key))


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
                cursor.execute("SELECT set_config('lock_timeout', %s, true)", [LOCK_WAIT])
            count_phrase(key, phrase, quality)
    except DatabaseError:
        logger.warning("A search without results could not be counted.")


def count_again(key, quality, now):
    return SearchMiss.objects.filter(key=key).update(
        count=F("count") + 1, quality=quality, last_searched_at=now
    )


def count_phrase(key, phrase, quality):
    now = timezone.now()
    if count_again(key, quality, now):
        return
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [NEW_PHRASE_LOCK])
    # Another request may have added the same words while this one waited.
    if count_again(key, quality, now):
        return
    excess = SearchMiss.objects.count() - MAX_PHRASES + 1
    if excess > 0:
        # Words asked once make room first, so a flood cannot push out the common ones.
        rarest = SearchMiss.objects.order_by("count", "last_searched_at", "pk")[:excess]
        SearchMiss.objects.filter(pk__in=list(rarest.values_list("pk", flat=True))).delete()
    SearchMiss.objects.create(key=key, phrase=phrase, quality=quality, last_searched_at=now)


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
