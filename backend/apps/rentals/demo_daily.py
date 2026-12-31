"""Small daily records of the shop: a withdrawn closure, a repair, and unanswered searches."""

from datetime import timedelta

from apps.catalog.models import SearchMiss
from apps.catalog.queries import model_cards
from apps.catalog.search import search_catalog
from apps.catalog.search_misses import note_search

from .closures import cancel_emergency_closure, record_emergency_closure
from .demo_clock import at
from .models import EmergencyClosure, Unit
from .services import record_repair, update_unit

CLOSURE_REASON = "صيانة كهرباء المبنى."
REPAIRED_MODEL = "shure-sm58"
# Words of the trade that no item is named after yet, and how often they were asked.
SEARCHES = (("رافعة", 5), ("سقالة", 3), ("ليزر تسوية", 2), ("جهاز دخان", 1))


def ensure_cancelled_closure(operator, days):
    """Recorded for the wrong day, then withdrawn. No demo booking is near its dates."""
    if EmergencyClosure.objects.filter(reason=CLOSURE_REASON, actor=operator).exists():
        return
    recorded = days.moment(-2, 10)
    with at(recorded):
        closure = record_emergency_closure(
            operator, days.moment(25, 9), days.moment(25, 18), CLOSURE_REASON
        )
    with at(recorded + timedelta(minutes=15)):
        cancel_emergency_closure(operator, closure.pk, "سُجّل ليوم خطأ. الصيانة أُجّلت.")


def ensure_repaired_unit(operator, days):
    units = Unit.objects.filter(model__slug=REPAIRED_MODEL)
    if units.filter(repairs__isnull=False).exists():
        return
    unit = units.filter(physical_state=Unit.State.READY).order_by("-asset_no").first()
    if unit is None:
        return
    with at(days.moment(-4, 11)):
        update_unit(operator, unit.pk, {"physical_state": Unit.State.MAINTENANCE})
    with at(days.moment(-2, 15)):
        record_repair(operator, unit.pk, "بُدّلت شبكة الرأس، وجُرّب الصوت.")


def ensure_unanswered_searches(days):
    if SearchMiss.objects.exists():
        return
    for age, (words, times) in enumerate(SEARCHES, start=1):
        with at(days.moment(-age, 13)):
            _, quality = search_catalog(model_cards(), {"q": words})
            for _ in range(times):
                note_search({"q": words}, quality)
