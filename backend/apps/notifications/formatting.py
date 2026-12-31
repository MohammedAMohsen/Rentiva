from datetime import datetime, time, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import formats
from django.utils.translation import gettext


def money(minor, currency, exponent):
    value = Decimal(minor).scaleb(-exponent)
    return f"{value:,.{exponent}f} {currency}"


def fact_money(facts, key):
    return money(facts[key], facts["currency"], facts["exponent"])


def local_time(value, zone):
    """A stored ISO time as a person reads it, on the clock of the rental location."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    local = value.astimezone(ZoneInfo(zone))
    return f"{formats.date_format(local, 'j F Y')} · {local:%H:%M}"


def local_deadline(value, zone):
    """The last moment something is allowed. Midnight is written as the day that ends then."""
    if isinstance(value, str):
        value = datetime.fromisoformat(value)
    local = value.astimezone(ZoneInfo(zone))
    if local.time() != time():
        return local_time(value, zone)
    day = local.date() - timedelta(days=1)
    return gettext("the end of %(day)s") % {"day": formats.date_format(day, "j F Y")}


def localized(names, language, fallback=""):
    return names.get(language) or names.get("en") or names.get("ar") or fallback
