"""Run a service as if it were called at another moment. Local demo only.

Handover and return are accepted only inside working hours, so a command that
runs at night or on a Friday could never reach those states. The seed moves the
clock of its own process instead of writing the result into the tables.
"""

from contextlib import contextmanager
from datetime import datetime, timedelta

from django.conf import settings
from django.utils import timezone

from apps.accounts.operating import current_operating_version

from .calendar import RentalCalendar


@contextmanager
def at(moment):
    if not settings.DEMO_MODE:
        raise RuntimeError("Only the local demo may move the clock.")
    real = timezone.now
    shift = moment - real()
    # It keeps ticking, so rows of one step still have an order.
    timezone.now = lambda: real() + shift
    try:
        yield
    finally:
        timezone.now = real


class WorkingDays:
    """Moments counted in working days from today: -1 is the last one, 1 the next."""

    def __init__(self):
        self.calendar = RentalCalendar.from_configuration(
            current_operating_version().configuration
        )
        self.today = timezone.now().astimezone(self.calendar.zone).date()

    def day(self, offset):
        step = timedelta(days=1 if offset > 0 else -1)
        day = self.today
        for _ in range(abs(offset)):
            day += step
            while not self.calendar.is_open(day):
                day += step
        return day

    def moment(self, offset, hour, minute=0):
        return datetime(
            *self.day(offset).timetuple()[:3], hour, minute, tzinfo=self.calendar.zone
        )
