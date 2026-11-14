from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from django.conf import settings
from django.utils import timezone


def support_hours(now=None):
    configuration = settings.SUPPORT_HOURS
    if not settings.ISOLATED_SUPPORT:
        return {"configured": False, "open": False, "next_opening": None}
    zone = ZoneInfo(configuration["timezone"])
    local = (now or timezone.now()).astimezone(zone)
    opening = datetime.strptime(configuration["opens"], "%H:%M").time()
    closing = datetime.strptime(configuration["closes"], "%H:%M").time()
    next_opening = None
    is_open = False
    for offset in range(370):
        day = local.date() + timedelta(days=offset)
        if day.weekday() not in configuration["weekdays"] or str(day) in configuration["holidays"]:
            continue
        begin = datetime.combine(day, opening, zone)
        end = datetime.combine(day, closing, zone)
        if begin <= local < end:
            is_open = True
            break
        if begin > local:
            next_opening = begin.isoformat()
            break
    return {
        "configured": True,
        "timezone": configuration["timezone"],
        "weekdays": configuration["weekdays"],
        "opens": configuration["opens"],
        "closes": configuration["closes"],
        "holidays": configuration["holidays"],
        "open": is_open,
        "next_opening": next_opening,
    }
