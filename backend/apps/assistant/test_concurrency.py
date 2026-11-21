from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from time import monotonic, sleep

from django.db import close_old_connections, connection, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone

from apps.accounts.models import User

from .accounting import (
    AssistantError,
    begin_turn,
    database_timeouts,
    finish_turn,
    reconcile_round,
    reserve_round,
)
from .models import AccountingLock, AssistantSession, AssistantTurn, DailyBudget, QuotaBucket
from .retention import clear_account
from .test_accounting import FIXTURE_ACCOUNTING, account_principal


@override_settings(ISOLATED_ASSISTANT=True, ASSISTANT_ACCOUNTING=FIXTURE_ACCOUNTING)
class AccountingConcurrencyTests(TransactionTestCase):
    def setUp(self):
        # TransactionTestCase flushes migration data between cases.
        AccountingLock.objects.get_or_create(pk=1)
        self.principals = [account_principal(f"assistant-race-{index}") for index in range(3)]

    def race(self, actions):
        barrier = Barrier(len(actions), timeout=10)
        pids = []

        def contender(action):
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                try:
                    return action()
                except AssistantError as error:
                    return str(error.detail["code"])
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=len(actions)) as pool:
            futures = [pool.submit(contender, action) for action in actions]
            results = [future.result(timeout=15) for future in futures]
        self.assertEqual(len(set(pids)), len(actions))
        return results

    def while_locked(self, lock, action, timeout=4):
        barrier = Barrier(2, timeout=10)
        pids = []

        def contender():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                started = monotonic()
                try:
                    result = action()
                except AssistantError as error:
                    result = str(error.detail["code"])
                return result, monotonic() - started
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                lock()
                future = pool.submit(contender)
                barrier.wait()
                result = future.result(timeout=timeout)
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    self.assertNotEqual(pids[0], cursor.fetchone()[0])
        return result

    def test_admission_waits_for_owner_and_accounting_only_within_remaining_deadline(self):
        principal = self.principals[0]
        locks = [
            lambda: User.objects.select_for_update(no_key=True).get(pk=principal.owner_id),
            lambda: AccountingLock.objects.select_for_update().get(pk=1),
        ]
        for lock in locks:
            with self.subTest(lock=lock):
                result, elapsed = self.while_locked(
                    lock,
                    lambda: begin_turn(
                        principal, deadline_at=timezone.now() + timedelta(seconds=0.2)
                    ),
                )
                self.assertIn(result, {"assistant_unavailable", "assistant_turn_expired"})
                self.assertLess(elapsed, 1)
                self.assertFalse(AssistantSession.objects.exists())
                self.assertFalse(AssistantTurn.objects.exists())
                self.assertFalse(QuotaBucket.objects.exists())
                self.assertFalse(DailyBudget.objects.exists())

    def test_default_twenty_second_deadline_bounds_an_independently_held_accounting_lock(self):
        result, elapsed = self.while_locked(
            lambda: AccountingLock.objects.select_for_update().get(pk=1),
            lambda: begin_turn(self.principals[0]),
            timeout=22,
        )
        self.assertIn(result, {"assistant_unavailable", "assistant_turn_expired"})
        self.assertGreater(elapsed, 19)
        self.assertLess(elapsed, 21)
        self.assertFalse(AssistantTurn.objects.exists())
        self.assertFalse(QuotaBucket.objects.exists())

    def test_database_wait_timeout_restores_and_preserves_the_outer_transaction(self):
        def attempt():
            with transaction.atomic():
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '3s'")
                    cursor.execute("SET LOCAL lock_timeout = '2s'")
                expected = database_timeouts()
                try:
                    begin_turn(
                        self.principals[0],
                        deadline_at=timezone.now() + timedelta(seconds=0.2),
                    )
                except AssistantError:
                    self.assertEqual(database_timeouts(), expected)
                    self.assertTrue(User.objects.filter(pk=self.principals[0].owner_id).exists())
                    return "refused_safely"
                return "unexpected_admission"

        result, elapsed = self.while_locked(
            lambda: AccountingLock.objects.select_for_update().get(pk=1), attempt
        )
        self.assertEqual(result, "refused_safely")
        self.assertLess(elapsed, 1)

    def test_successful_admission_after_wait_keeps_the_original_deadline(self):
        principal = self.principals[0]
        barrier = Barrier(2, timeout=10)
        pids = []
        deadline_at = timezone.now() + timedelta(seconds=3)

        def begin():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                return begin_turn(principal, deadline_at=deadline_at)[1]
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                AccountingLock.objects.select_for_update().get(pk=1)
                future = pool.submit(begin)
                barrier.wait()
                wait_until = monotonic() + 2
                while monotonic() < wait_until:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pids[0]])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("Admission did not wait on the independent accounting lock.")
                sleep(0.15)
            turn = future.result(timeout=3)
        self.assertEqual(turn.deadline_at, deadline_at)
        self.assertLess((turn.deadline_at - turn.created_at).total_seconds(), 2.9)

    def test_expiring_reservation_and_finish_waits_cannot_charge_or_save_selection(self):
        session, turn = begin_turn(self.principals[0])
        for action in (
            lambda: reserve_round(turn.pk),
            lambda: finish_turn(turn.pk, "suggested", [{"model": "camera", "quantity": 1}]),
        ):
            AssistantTurn.objects.filter(pk=turn.pk).update(
                deadline_at=timezone.now() + timedelta(seconds=0.2)
            )
            result, elapsed = self.while_locked(
                lambda: AccountingLock.objects.select_for_update().get(pk=1), action
            )
            self.assertIn(result, {False, "assistant_unavailable", "assistant_turn_expired"})
            self.assertLess(elapsed, 1)
            self.assertFalse(DailyBudget.objects.exists())
            self.assertFalse(turn.reservations.exists())
        session.refresh_from_db()
        self.assertEqual(session.selection, [])

    def test_late_reconciliation_wait_is_short_and_unknown_usage_keeps_its_charge(self):
        _, turn = begin_turn(self.principals[0])
        reservation = reserve_round(turn.pk)
        AssistantTurn.objects.filter(pk=turn.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1)
        )
        usage = {"authority": "local_fake", "input_tokens": 100, "output_tokens": 50}
        result, elapsed = self.while_locked(
            lambda: AccountingLock.objects.select_for_update().get(pk=1),
            lambda: reconcile_round(reservation.pk, usage),
        )
        self.assertIn(result, {"assistant_unavailable", "assistant_turn_expired"})
        self.assertLess(elapsed, 2)
        self.assertFalse(reconcile_round(reservation.pk))
        reservation.refresh_from_db()
        self.assertEqual(reservation.state, "reserved")
        self.assertEqual(DailyBudget.objects.get().units, 14000)
        self.assertTrue(reconcile_round(reservation.pk, usage))
        self.assertEqual(DailyBudget.objects.get().units, 300)

    def test_different_connections_cannot_exceed_two_global_slots(self):
        results = self.race(
            [
                lambda principal=principal: begin_turn(principal)[1].pk
                for principal in self.principals
            ]
        )
        self.assertEqual(results.count("assistant_busy"), 1)
        self.assertEqual(AssistantTurn.objects.filter(status="active").count(), 2)

    def test_different_connections_cannot_start_two_turns_for_one_account(self):
        results = self.race([lambda: begin_turn(self.principals[0])[1].pk for _ in range(2)])
        self.assertEqual(results.count("assistant_busy"), 1)
        self.assertEqual(AssistantTurn.objects.filter(status="active").count(), 1)

    def test_logout_keeps_worker_slot_until_that_worker_returns(self):
        first, second, third = self.principals
        _, first_turn = begin_turn(first)
        begin_turn(second)
        clear_account(User.objects.get(pk=first.owner_id))
        with self.assertRaises(AssistantError) as caught:
            begin_turn(third)
        self.assertEqual(str(caught.exception.detail["code"]), "assistant_busy")
        self.assertFalse(finish_turn(first_turn.pk, "suggested"))
        begin_turn(third)

    def test_simultaneous_reservations_cannot_overspend_fixture_budget(self):
        turns = [begin_turn(principal)[1] for principal in self.principals[:2]]
        with override_settings(
            ASSISTANT_ACCOUNTING={**FIXTURE_ACCOUNTING, "daily_budget_units": 14000}
        ):
            results = self.race([lambda turn=turn: reserve_round(turn.pk).pk for turn in turns])
        self.assertEqual(results.count("assistant_budget"), 1)
        self.assertEqual(DailyBudget.objects.get().units, 14000)
        self.assertEqual(sum(AssistantSession.objects.values_list("input_tokens", flat=True)), 8000)

    def test_simultaneous_authoritative_reconciliations_refund_only_once(self):
        session, turn = begin_turn(self.principals[0])
        reservation = reserve_round(turn.pk)
        usage = {"authority": "local_fake", "input_tokens": 100, "output_tokens": 50}
        results = self.race([lambda: reconcile_round(reservation.pk, usage) for _ in range(2)])
        self.assertEqual(results, [True, True])
        self.assertEqual(DailyBudget.objects.get().units, 300)
        session.refresh_from_db()
        self.assertEqual((session.input_tokens, session.output_tokens), (100, 50))

    def test_logout_wins_while_finish_waits_on_owner_lock_and_context_cannot_return(self):
        principal = self.principals[0]
        session, turn = begin_turn(principal, context={"task": "synthetic private task"})
        barrier = Barrier(2, timeout=10)
        pids = []

        def finish():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    pids.append(cursor.fetchone()[0])
                barrier.wait()
                return finish_turn(turn.pk, "suggested", [{"model": "camera", "quantity": 1}])
            finally:
                connection.close()

        with ThreadPoolExecutor(max_workers=1) as pool:
            with transaction.atomic():
                owner = User.objects.select_for_update(no_key=True).get(pk=principal.owner_id)
                future = pool.submit(finish)
                barrier.wait()
                deadline = monotonic() + 5
                while monotonic() < deadline:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pids[0]])
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.01)
                else:
                    self.fail("Finishing the turn did not wait for the owner lock.")
                clear_account(owner)
            self.assertFalse(future.result(timeout=10))
        session.refresh_from_db()
        self.assertEqual((session.context, session.selection), ({}, []))
