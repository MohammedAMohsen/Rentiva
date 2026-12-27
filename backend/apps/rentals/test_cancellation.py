from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from unittest import TestCase

from .cancellation import CancelledDays, cancellation_fee


class CancellationFeeTests(TestCase):
    def setUp(self):
        self.pickup = datetime(2026, 11, 15, 7, tzinfo=UTC)
        self.days = [
            CancelledDays(
                SimpleNamespace(daily_minor=4000), date(2026, 11, 16), date(2026, 11, 16)
            ),
            CancelledDays(
                SimpleNamespace(daily_minor=6000), date(2026, 11, 17), date(2026, 11, 17)
            ),
        ]

    def test_exact_24_hours_gets_full_refund(self):
        boundary = self.pickup - timedelta(hours=24)
        self.assertEqual(cancellation_fee(self.days, self.pickup, boundary), 0)
        self.assertEqual(
            cancellation_fee(self.days, self.pickup, boundary + timedelta(microseconds=1)), 4000
        )

    def test_grace_cannot_waive_a_no_show(self):
        self.assertEqual(
            cancellation_fee(self.days, self.pickup, self.pickup, no_show=True, free_cancel=True),
            4000,
        )

    def test_no_show_uses_first_cancelled_saved_day_even_if_segments_are_unordered(self):
        self.assertEqual(
            cancellation_fee(self.days[::-1], self.pickup, self.pickup, no_show=True), 4000
        )

    def test_company_inability_has_no_fee_even_after_pickup_window(self):
        self.assertEqual(
            cancellation_fee(self.days, self.pickup, self.pickup, company_inability=True), 0
        )
