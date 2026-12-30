from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.utils import formats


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


def localized(names, language, fallback=""):
    return names.get(language) or names.get("en") or names.get("ar") or fallback
