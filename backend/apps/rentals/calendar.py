from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from rest_framework.exceptions import APIException, ValidationError


class RentalSettingsUnavailable(APIException):
    status_code = 503
    default_code = "rental_settings_unavailable"
    default_detail = "Headquarters rental settings are unavailable."


@dataclass(frozen=True)
class RentalCalendar:
    zone: ZoneInfo
    workdays: frozenset[int]
    holidays: frozenset[date]
    opens: time
    closes: time
    pickup_start: time
    pickup_end: time
    return_due: time
    minimum_days: int
    maximum_days: int
    horizon_days: int

    @classmethod
    def from_configuration(cls, configuration):
        schedule = configuration.get("calendar")
        if not schedule:
            raise RentalSettingsUnavailable()
        return cls(
            zone=ZoneInfo(schedule["timezone"]),
            workdays=frozenset(schedule["workdays"]),
            holidays=frozenset(date.fromisoformat(day) for day in schedule["holidays"]),
            opens=time.fromisoformat(schedule["opens"]),
            closes=time.fromisoformat(schedule["closes"]),
            pickup_start=time.fromisoformat(schedule["pickup_start"]),
            pickup_end=time.fromisoformat(schedule["pickup_end"]),
            return_due=time.fromisoformat(schedule["return_due"]),
            minimum_days=schedule["minimum_days"],
            maximum_days=schedule["maximum_days"],
            horizon_days=schedule["horizon_days"],
        )

    @classmethod
    def current(cls, active, saved):
        """Follow today's opening days, which can change after a booking saved its version."""
        published = active and active.configuration.get("calendar")
        return cls.from_configuration((active if published else saved).configuration)

    def is_open(self, day):
        return day.weekday() in self.workdays and day not in self.holidays

    def instant(self, day, clock):
        return datetime.combine(day, clock, self.zone).astimezone(UTC)

    def validate_dates(self, start, end, now):
        today = now.astimezone(self.zone).date()
        if not today <= start <= end <= today + timedelta(days=self.horizon_days):
            raise ValidationError({"end_date": "Choose dates within the local booking horizon."})
        days = (end - start).days + 1
        if not self.minimum_days <= days <= self.maximum_days:
            raise ValidationError(
                {"end_date": "Choose a period within the rental duration limits."}
            )
        if not self.is_open(start) or not self.is_open(end):
            raise ValidationError({"dates": "Pickup and return must fall on open days."})
        if now >= self.instant(start, self.pickup_end):
            raise ValidationError({"start_date": "The pickup window has passed."})
        return days

    def next_workday(self, day):
        for _ in range(366):
            day += timedelta(days=1)
            if self.is_open(day):
                return day
        return None

    def occupancy_end(self, end, handling_minutes, *, returned_at=None):
        # Work remaining after closing carries over to subsequent open days.
        due = returned_at or self.instant(end, self.return_due)
        minutes_today = timedelta()
        if self.is_open(end):
            start = max(due, self.instant(end, self.opens))
            minutes_today = max(timedelta(), self.instant(end, self.closes) - start)
        remaining = max(
            timedelta(),
            timedelta(minutes=handling_minutes) - minutes_today,
        )
        for _ in range(366):
            end += timedelta(days=1)
            if not self.is_open(end):
                continue
            opening = self.instant(end, self.opens)
            pickup = self.instant(end, self.pickup_start)
            if opening + remaining <= pickup:
                return pickup
            remaining = max(timedelta(), remaining - (self.instant(end, self.closes) - opening))
        return None
