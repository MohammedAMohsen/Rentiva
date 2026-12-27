from dataclasses import dataclass
from datetime import date, datetime, timedelta


@dataclass(frozen=True)
class CancelledDays:
    segment: object
    start: date
    end: date

    @property
    def rent(self):
        return self.segment.daily_minor * ((self.end - self.start).days + 1)


def grace_deadline(revision):
    """Only agreements that promised a grace period have a saved cutoff."""
    saved = revision.agreement["cancellation"].get("grace_ends_at")
    return min(datetime.fromisoformat(saved), revision.pickup_at) if saved else None


def cancellation_fee(
    days, pickup_at, now, *, no_show=False, company_inability=False, free_cancel=False
):
    if not days or company_inability:
        return 0
    if not no_show and (free_cancel or pickup_at - now >= timedelta(hours=24)):
        return 0
    # Call separately for each slot: a retained slot can have several saved prices.
    first = min(days, key=lambda part: part.start)
    return min(first.segment.daily_minor, sum(part.rent for part in days))
