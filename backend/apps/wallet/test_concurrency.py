from concurrent.futures import ThreadPoolExecutor
from tempfile import TemporaryDirectory
from threading import Barrier
from time import monotonic, sleep

from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase, override_settings

from apps.accounts.models import OperatingState
from apps.accounts.operating import CommercialOperationsDisabled
from apps.notifications.models import Delivery, Event, Notification

from .ledger import reconcile_wallet
from .models import (
    FundAllocation,
    FundingSource,
    LedgerEntry,
    TopUpRequest,
    VerifiedTransfer,
    Wallet,
)
from .services import TransferAlreadyVerified, approve_topup, match_transfer, submit_topup
from .test_fixtures import account, match_values, set_operating, upload_proof


@override_settings(DEMO_MODE=True)
class WalletConcurrencyTests(TransactionTestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        storage = override_settings(PRIVATE_MEDIA_ROOT=temporary.name)
        storage.enable()
        self.addCleanup(storage.disable)
        self.finance = account("race-finance", "finance")
        self.first = account("race-first")
        self.second = account("race-second")
        set_operating(self.finance, True)

    def test_a5_two_wallets_cannot_credit_one_verified_transfer(self):
        cases = []
        for owner in (self.first, self.second):
            proof = upload_proof(owner, text=owner.username)
            topup, _ = submit_topup(owner, proof.public_id, 12500, "000071")
            match_transfer(self.finance, topup.public_id, **match_values())
            cases.append(topup)
        self.assertNotEqual(cases[0].evidence.checksum, cases[1].evidence.checksum)
        inserts = Barrier(2, timeout=10)

        def approve(topup):
            def collide(execute, sql, params, many, context):
                if sql.startswith('INSERT INTO "wallet_verifiedtransfer"'):
                    inserts.wait()
                return execute(sql, params, many, context)

            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pid = cursor.fetchone()[0]
                review = topup.reviews.first()
                try:
                    with connection.execute_wrapper(collide):
                        result = approve_topup(self.finance, topup.public_id, review.public_id)
                    return pid, result.state
                except TransferAlreadyVerified:
                    return pid, "duplicate"
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=2) as pool:
            outcomes = list(pool.map(approve, cases))
        self.assertNotEqual(outcomes[0][0], outcomes[1][0])
        self.assertCountEqual([state for _, state in outcomes], ["approved", "duplicate"])
        for model in (
            VerifiedTransfer,
            FundingSource,
            LedgerEntry,
            FundAllocation,
        ):
            self.assertEqual(model.objects.count(), 1, model.__name__)
        approved = Event.objects.get(kind="topup.approved")
        self.assertEqual(Notification.objects.filter(event=approved).count(), 1)
        self.assertEqual(Delivery.objects.filter(notification__event=approved).count(), 1)
        self.assertCountEqual(
            Wallet.objects.values_list("available_minor", flat=True),
            [0, 12500],
        )
        for topup in cases:
            reconcile_wallet(topup.wallet_id)

    def test_topup_waits_for_the_commercial_gate_and_rechecks_after_close(self):
        proof = upload_proof(self.first)
        reached_lock = Barrier(2, timeout=10)
        pids = []

        def submit():
            def before_gate(execute, sql, params, many, context):
                if "FROM accounts_operatingstate WHERE id=1 FOR SHARE" in sql:
                    reached_lock.wait()
                return execute(sql, params, many, context)

            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                with connection.execute_wrapper(before_gate):
                    submit_topup(self.first, proof.public_id, 1000, "000077")
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                OperatingState.objects.select_for_update().get(pk=1)
                set_operating(self.finance, False)
                attempt = pool.submit(submit)
                reached_lock.wait()
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pids[0]])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("The submitter did not wait on the protected operating state.")
            with self.assertRaises(CommercialOperationsDisabled):
                attempt.result(timeout=10)
        self.assertFalse(TopUpRequest.objects.exists())
        self.assertFalse(Wallet.objects.exists())
        self.assertFalse(Event.objects.exists())
