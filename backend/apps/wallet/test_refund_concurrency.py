from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.db import close_old_connections, connection
from django.test import TransactionTestCase, override_settings

from apps.rentals.booking import BookingConflict

from .ledger import reconcile_wallet
from .models import LedgerEntry, RefundAttempt, RefundRequest
from .refund_fixtures import refund_source
from .refund_processing import match_refund_part, start_refund_part
from .refunds import preview_refund, request_refund
from .test_fixtures import account


@override_settings(ISOLATED_REFUNDS=True)
class RefundConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.owner = account("concurrent-refund-owner")
        self.finance = account("concurrent-refund-finance", "finance")
        self.source, self.destination = refund_source(self.owner, self.finance, 100, "race")

    def race(self, action):
        barrier = Barrier(2, timeout=10)

        def execute(number):
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                barrier.wait()
                try:
                    return pid, action(number)
                except BookingConflict as error:
                    return pid, error.default_code
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(execute, range(2)))
        self.assertNotEqual(results[0][0], results[1][0])
        return [value for _, value in results]

    def part(self):
        preview = preview_refund(self.owner, 100)
        refund, _ = request_refund(self.owner, "request", preview["preview_id"])
        return refund.parts.get()

    def test_two_previews_cannot_hold_the_same_last_money(self):
        previews = [preview_refund(self.owner, 100) for _ in range(2)]

        def action(number):
            request_refund(self.owner, f"competing-{number}", previews[number]["preview_id"])
            return "created"

        self.assertCountEqual(self.race(action), ["created", "refund_preview_changed"])
        self.assertEqual(RefundRequest.objects.count(), 1)
        reconcile_wallet(self.source.wallet_id)

    def test_concurrent_send_reserves_one_durable_attempt(self):
        part = self.part()
        results = self.race(
            lambda number: str(start_refund_part(self.finance, f"send-{number}", part.pk).pk)
        )
        self.assertEqual(len(set(results)), 1)
        self.assertEqual(RefundAttempt.objects.count(), 1)
        reconcile_wallet(self.source.wallet_id)

    def test_concurrent_match_posts_once_and_same_key_replays(self):
        part = self.part()
        start_refund_part(self.finance, "send", part.pk)
        attempt = RefundAttempt.objects.get(part=part)

        def match(number):
            return str(
                match_refund_part(
                    self.finance,
                    "same-match",
                    part.pk,
                    send_reference=attempt.send_reference,
                    amount_minor=100,
                    currency="USD",
                    destination_id=self.destination.pk,
                    outcome="complete",
                    verification_reference="concurrent-outcome",
                    reason="Trusted channel outcome",
                ).pk
            )

        self.assertEqual(len(set(self.race(match))), 1)
        self.assertEqual(LedgerEntry.objects.filter(kind="external_refund").count(), 1)
        reconcile_wallet(self.source.wallet_id)
