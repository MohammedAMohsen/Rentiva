from datetime import timedelta
from io import StringIO
from unittest.mock import patch

from django.core.management import CommandError, call_command
from django.db import connection
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.utils import timezone

from apps.rentals.booking_fixtures import fund_wallet

from .balance_check import check_wallet
from .models import (
    FundAllocation,
    FundingSource,
    Hold,
    LedgerEntry,
    RefundAttempt,
    RefundPart,
    Wallet,
)
from .refund_fixtures import refund_source
from .refund_processing import recover_refund_attempt, start_refund_part
from .refunds import preview_refund, request_refund
from .tasks import check_wallet_balances, scan_refund_attempts, scan_settlement_deadlines
from .test_fixtures import account


@override_settings(DEMO_MODE=True)
class BalanceCheckTests(TestCase):
    def setUp(self):
        self.finance = account("balance-finance", "finance")
        self.owner = account("balance-owner")
        self.other = account("balance-other")
        self.source, _ = refund_source(self.owner, self.finance, 500, "balance")
        self.wallet = Wallet.objects.get(owner=self.owner)
        self.clean = fund_wallet(self.other, self.finance, 700)
        refund, _ = request_refund(
            self.owner, "balance", preview_refund(self.owner, 200)["preview_id"]
        )
        self.part = refund.parts.get()

    def test_matching_wallets_are_silent(self):
        with self.assertNoLogs("apps.wallet", "ERROR"):
            self.assertEqual(check_wallet_balances(), {"checked": 2, "different": 0, "failed": 0})

    def test_every_kind_of_difference_is_reported_and_none_is_corrected(self):
        entry = LedgerEntry.objects.get(wallet=self.wallet, kind="hold")
        cases = (
            (Wallet, self.wallet.pk, {"available_minor": 299}, "wallet available"),
            (Wallet, self.wallet.pk, {"held_minor": 201}, "wallet held"),
            (Wallet, self.wallet.pk, {"refundable_rent_minor": 5}, "refundable rent"),
            (FundingSource, self.source.pk, {"available_minor": 301}, "source"),
            (Hold, self.part.hold_id, {"remaining_minor": 199}, "hold"),
            (LedgerEntry, entry.pk, {"delta_available": -199}, "wallet available"),
            (FundAllocation, entry.allocations.get().pk, {"amount_minor": 150}, "entry"),
            (RefundPart, self.part.pk, {"amount_minor": 150}, "refund part"),
            (RefundPart, self.part.pk, {"state": "complete"}, "refund part"),
        )
        for model, identifier, damage, expected in cases:
            with self.subTest(model=model.__name__, damage=damage):
                row = model.objects.filter(pk=identifier)
                original = row.values(*damage).get()
                row.update(**damage)
                with self.assertLogs("apps.wallet", "ERROR") as logs:
                    result = check_wallet_balances()
                self.assertEqual(result, {"checked": 2, "different": 1, "failed": 0})
                self.assertIn(f"Wallet {self.wallet.pk}: {expected}", "\n".join(logs.output))
                self.assertNotIn(self.owner.email, "\n".join(logs.output))
                self.assertEqual(row.values(*damage).get(), damage)
                row.update(**original)
        self.assertEqual(check_wallet_balances()["different"], 0)

    def test_command_shows_differences_and_fails(self):
        output = StringIO()
        call_command("check_wallet_balances", stdout=output)
        self.assertIn('"different": 0', output.getvalue())
        Wallet.objects.filter(pk=self.clean.pk).update(available_minor=699)
        with self.assertLogs("apps.wallet", "ERROR") as logs, self.assertRaises(CommandError):
            call_command("check_wallet_balances", stdout=output)
        self.assertIn("recorded 699, movements give 700", logs.output[0])

    def test_one_unreadable_wallet_does_not_stop_the_check(self):
        def check(identifier):
            if identifier == self.wallet.pk:
                raise RuntimeError("Synthetic broken record")
            return check_wallet(identifier)

        with (
            patch("apps.wallet.balance_check.check_wallet", side_effect=check),
            self.assertLogs("apps.wallet", "ERROR") as logs,
        ):
            self.assertEqual(
                check_wallet_balances(), {"checked": 1, "different": 0, "failed": 1}
            )
            with self.assertRaises(CommandError):
                call_command("check_wallet_balances", stdout=StringIO())
        self.assertIn("RuntimeError", logs.output[0])
        self.assertNotIn("Synthetic broken record", "".join(logs.output))

    def test_query_count_does_not_grow_with_movements(self):
        def queries():
            with CaptureQueriesContext(connection) as captured:
                check_wallet_balances()
            return len(captured)

        first = queries()
        for _ in range(5):
            fund_wallet(self.owner, self.finance, 10)
        self.assertEqual(queries(), first)


@override_settings(DEMO_MODE=True)
class ScanIsolationTests(TestCase):
    """One broken record must not stop the records behind it."""

    def test_one_broken_refund_does_not_stop_the_scan(self):
        finance = account("scan-finance", "finance")
        for number in range(2):
            owner = account(f"scan-owner-{number}")
            refund_source(owner, finance, 100, f"scan-{number}")
            refund, _ = request_refund(owner, "scan", preview_refund(owner, 100)["preview_id"])
            start_refund_part(finance, f"scan-{number}", refund.parts.get().pk)
        RefundAttempt.objects.update(started_at=timezone.now() - timedelta(minutes=20))
        broken = RefundAttempt.objects.order_by("started_at", "pk").first().pk

        def recover(identifier):
            if identifier == broken:
                raise RuntimeError("Synthetic broken record")
            return recover_refund_attempt(identifier)

        with (
            patch("apps.wallet.refund_processing.recover_refund_attempt", side_effect=recover),
            self.assertLogs("apps.wallet", "ERROR"),
        ):
            self.assertEqual(scan_refund_attempts(), 1)

    def test_one_broken_claim_does_not_stop_the_scan(self):
        seen = []

        def flag(identifier):
            seen.append(identifier)
            if len(seen) == 1:
                raise RuntimeError("Synthetic broken record")

        with (
            patch("apps.wallet.tasks.due_settlements", return_value=["first", "second"]),
            patch("apps.wallet.tasks.flag_settlement_review", side_effect=flag),
            self.assertLogs("apps.wallet", "ERROR"),
        ):
            scan_settlement_deadlines()
        self.assertEqual(seen, ["first", "second"])
