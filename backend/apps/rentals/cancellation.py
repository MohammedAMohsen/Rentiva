from dataclasses import dataclass
from datetime import date, timedelta


@dataclass(frozen=True)
class CancelledDays:
    segment: object
    start: date
    end: date

    @property
    def rent(self):
        return self.segment.daily_minor * ((self.end - self.start).days + 1)


def cancellation_fee(days, pickup_at, now, *, no_show=False, company_inability=False):
    if not days or company_inability or (not no_show and pickup_at - now >= timedelta(hours=24)):
        return 0
    # Call separately for each slot: a retained slot can have several saved prices.
    first = min(days, key=lambda part: part.start)
    return min(first.segment.daily_minor, sum(part.rent for part in days))
