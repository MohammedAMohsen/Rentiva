from datetime import timedelta
from unittest.mock import patch

from django.db import DatabaseError, connection, transaction
from django.test import TestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.accounts.models import User

from .accounting import (
    AssistantError,
    begin_turn,
    database_timeouts,
    deadline_queries,
    finish_turn,
    reconcile_round,
    reserve_round,
    restore_database_timeouts,
)
from .identity import Principal, private_key
from .models import AccountingLock, AssistantSession, AssistantTurn, DailyBudget, QuotaBucket
from .retention import end_session

FIXTURE_ACCOUNTING = {
    "input_token_units": 1,
    "output_token_units": 4,
    "daily_budget_units": 1000000,
    "schema_version": "local-v1",
}


def account_principal(name="assistant-account"):
    owner = User.objects.create_user(email=f"{name}@example.com", username=name)
    return Principal("account", private_key("account", owner.pk), owner.pk)


def guest_principal(name="synthetic-guest", ip="synthetic-ip"):
    return Principal("guest", private_key("guest", name), ip_key=private_key("ip", ip))


@override_settings(ISOLATED_ASSISTANT=True, ASSISTANT_ACCOUNTING=FIXTURE_ACCOUNTING)
class AccountingTests(TestCase):
    def setUp(self):
        AccountingLock.objects.get_or_create(pk=1)
        self.principal = account_principal()

    def assert_code(self, code, action):
        with self.assertRaises(AssistantError) as caught:
            action()
        self.assertEqual(str(caught.exception.detail["code"]), code)

    def test_configuration_missing_invalid_or_disabled_fails_closed(self):
        for config in (
            None,
            {},
            {**FIXTURE_ACCOUNTING, "input_token_units": True},
            {**FIXTURE_ACCOUNTING, "schema_version": ""},
        ):
            with self.subTest(config=config), override_settings(ASSISTANT_ACCOUNTING=config):
                self.assert_code("assistant_unavailable", lambda: begin_turn(self.principal))
        with override_settings(ISOLATED_ASSISTANT=False):
            self.assert_code("assistant_unavailable", lambda: begin_turn(self.principal))
        self.assertFalse(AssistantSession.objects.exists())

    def test_missing_database_accounting_guard_fails_closed(self):
        AccountingLock.objects.all().delete()
        self.assert_code("assistant_unavailable", lambda: begin_turn(self.principal))
        self.assertFalse(AssistantSession.objects.exists())

    def test_saved_deadline_is_absolute_and_cannot_be_extended_beyond_twenty_seconds(self):
        now = timezone.now()
        with patch("apps.assistant.accounting.timezone.now", return_value=now):
            _, turn = begin_turn(self.principal, deadline_at=now + timedelta(seconds=7))
            self.assertEqual(turn.deadline_at, now + timedelta(seconds=7))
            finish_turn(turn.pk, "fallback")
            _, turn = begin_turn(self.principal, deadline_at=now + timedelta(hours=1))
            self.assertEqual(turn.deadline_at, now + timedelta(seconds=20))

    def test_elapsed_admission_has_no_turn_session_or_quota_side_effect(self):
        self.assert_code(
            "assistant_turn_expired",
            lambda: begin_turn(self.principal, deadline_at=timezone.now()),
        )
        self.assertFalse(AssistantSession.objects.exists())
        self.assertFalse(AssistantTurn.objects.exists())
        self.assertFalse(QuotaBucket.objects.exists())

    def test_deadline_is_rechecked_after_locks_before_claiming_quota(self):
        from .accounting import lock_accounting

        now = [timezone.now()]
        deadline_at = now[0] + timedelta(seconds=20)

        def delayed_lock():
            lock_accounting()
            now[0] = deadline_at

        with (
            patch("apps.assistant.accounting.timezone.now", side_effect=lambda: now[0]),
            patch("apps.assistant.accounting.lock_accounting", side_effect=delayed_lock),
        ):
            self.assert_code(
                "assistant_turn_expired",
                lambda: begin_turn(self.principal, deadline_at=deadline_at),
            )
        self.assertFalse(AssistantSession.objects.exists())
        self.assertFalse(QuotaBucket.objects.exists())

    def test_request_deadline_prevents_cleanup_grace_and_keeps_unknown_usage_charged(self):
        session, turn = begin_turn(self.principal)
        reservation = reserve_round(turn.pk)
        expired = timezone.now() - timedelta(seconds=1)
        self.assert_code(
            "assistant_turn_expired",
            lambda: reconcile_round(
                reservation.pk,
                {"authority": "local_fake", "input_tokens": 100, "output_tokens": 50},
                deadline_at=expired,
            ),
        )
        self.assertFalse(
            finish_turn(
                turn.pk,
                "suggested",
                [{"model": "camera", "quantity": 1}],
                deadline_at=expired,
            )
        )
        self.assert_code(
            "assistant_turn_expired", lambda: reserve_round(turn.pk, deadline_at=expired)
        )
        reservation.refresh_from_db()
        session.refresh_from_db()
        self.assertEqual(reservation.state, "reserved")
        self.assertEqual(DailyBudget.objects.get().units, 14000)
        self.assertEqual(session.selection, [])

    def test_accounting_restores_outer_transaction_timeouts_on_success_and_refusal(self):
        original = database_timeouts()
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = '3s'")
                cursor.execute("SET LOCAL lock_timeout = '2s'")
            expected = database_timeouts()
            _, turn = begin_turn(self.principal)
            self.assertEqual(database_timeouts(), expected)
            self.assert_code("assistant_busy", lambda: begin_turn(self.principal))
            self.assertEqual(database_timeouts(), expected)
            reservation = reserve_round(turn.pk)
            self.assertEqual(database_timeouts(), expected)
            reconcile_round(
                reservation.pk,
                {"authority": "local_fake", "input_tokens": 100, "output_tokens": 50},
            )
            self.assertEqual(database_timeouts(), expected)
            finish_turn(turn.pk, "fallback")
            self.assertEqual(database_timeouts(), expected)
            restore_database_timeouts(original)

    def test_deadline_wrapper_preserves_shorter_parent_and_nested_domain_sql_limits(self):
        original = database_timeouts()
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SET LOCAL statement_timeout = '500ms'")
                cursor.execute("SET LOCAL lock_timeout = '300ms'")
            expected = database_timeouts()
            with connection.execute_wrapper(
                deadline_queries(timezone.now() + timedelta(seconds=20))
            ):
                self.assertEqual(database_timeouts(), expected)
                with connection.cursor() as cursor:
                    cursor.execute("SET LOCAL statement_timeout = '10ms'")
                    cursor.execute("SET LOCAL lock_timeout = '8ms'")
                self.assertEqual(database_timeouts(), ("10ms", "8ms"))
                with self.assertRaises(DatabaseError), transaction.atomic():
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_sleep(0.05)")
                self.assertEqual(database_timeouts(), ("10ms", "8ms"))
            restore_database_timeouts(original)
        self.assertEqual(database_timeouts(), original)

    def test_same_principal_and_global_slots_are_bounded(self):
        begin_turn(self.principal)
        self.assert_code("assistant_busy", lambda: begin_turn(self.principal))
        begin_turn(account_principal("assistant-second"))
        self.assert_code("assistant_busy", lambda: begin_turn(guest_principal()))
        self.assertEqual(AssistantTurn.objects.filter(status="active").count(), 2)

    def test_expired_lease_frees_slots_without_refunding_unknown_usage(self):
        _, turn = begin_turn(self.principal)
        reservation = reserve_round(turn.pk)
        AssistantTurn.objects.filter(pk=turn.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1)
        )
        begin_turn(self.principal)
        turn.refresh_from_db()
        reservation.refresh_from_db()
        self.assertEqual(turn.status, "timeout")
        self.assertEqual(DailyBudget.objects.get().units, 14000)
        self.assertEqual(reservation.state, "reserved")

    def test_guest_minute_and_day_quotas_survive_ending_and_rotating_task_sessions(self):
        principal = guest_principal()
        now = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        for index in range(10):
            current = now + timedelta(minutes=index // 3)
            with patch("apps.assistant.accounting.timezone.now", return_value=current):
                session, turn = begin_turn(principal)
                finish_turn(turn.pk, "fallback")
                end_session(principal, session.pk)
                if index == 2:
                    self.assert_code("assistant_quota", lambda: begin_turn(principal))
        with patch(
            "apps.assistant.accounting.timezone.now", return_value=now + timedelta(minutes=5)
        ):
            self.assert_code("assistant_quota", lambda: begin_turn(principal))
        self.assertEqual(QuotaBucket.objects.get(key=principal.key, window="day").turns, 10)

    def test_rotating_guest_cookies_cannot_bypass_ip_daily_limit(self):
        for index in range(20):
            principal = guest_principal(f"guest-{index}")
            _, turn = begin_turn(principal)
            finish_turn(turn.pk, "fallback")
        last = guest_principal("guest-over-ip-limit")
        self.assert_code("assistant_quota", lambda: begin_turn(last))
        self.assertFalse(QuotaBucket.objects.filter(key=last.key).exists())

    def test_account_minute_and_daily_quotas_span_all_task_sessions(self):
        now = timezone.now().replace(hour=12, minute=0, second=0, microsecond=0)
        for index in range(50):
            current = now + timedelta(minutes=index // 5)
            with patch("apps.assistant.accounting.timezone.now", return_value=current):
                _, turn = begin_turn(self.principal)
                finish_turn(turn.pk, "fallback")
                if index == 4:
                    self.assert_code("assistant_quota", lambda: begin_turn(self.principal))
        with patch(
            "apps.assistant.accounting.timezone.now", return_value=now + timedelta(minutes=15)
        ):
            self.assert_code("assistant_quota", lambda: begin_turn(self.principal))

    def test_session_ten_turns_do_not_reset_daily_quota(self):
        now = timezone.now()
        session_id = None
        for index in range(10):
            with patch(
                "apps.assistant.accounting.timezone.now",
                return_value=now + timedelta(minutes=index),
            ):
                session, turn = begin_turn(self.principal, session_id)
                session_id = session.pk
                finish_turn(turn.pk, "fallback")
        with patch(
            "apps.assistant.accounting.timezone.now", return_value=now + timedelta(minutes=11)
        ):
            self.assert_code(
                "assistant_session_limit", lambda: begin_turn(self.principal, session_id)
            )
        self.assertEqual(QuotaBucket.objects.get(key=self.principal.key, window="day").turns, 10)

    def test_worst_case_reservation_and_authoritative_reconciliation_are_idempotent(self):
        session, turn = begin_turn(self.principal)
        reservation = reserve_round(turn.pk)
        self.assertEqual(
            (reservation.input_tokens, reservation.output_tokens, reservation.units),
            (8000, 1500, 14000),
        )
        self.assertFalse(reconcile_round(reservation.pk))
        with self.assertRaises(ValidationError):
            reconcile_round(reservation.pk, {"input_tokens": 10, "output_tokens": 10})
        usage = {"authority": "local_fake", "input_tokens": 300, "output_tokens": 40}
        self.assertTrue(reconcile_round(reservation.pk, usage))
        self.assertTrue(reconcile_round(reservation.pk, usage))
        session.refresh_from_db()
        turn.refresh_from_db()
        self.assertEqual((session.input_tokens, session.output_tokens), (300, 40))
        self.assertEqual((turn.input_tokens, turn.output_tokens, turn.units), (300, 40, 460))
        self.assertEqual(DailyBudget.objects.get().units, 460)
        with self.assertRaises(ValidationError):
            reconcile_round(reservation.pk, {**usage, "output_tokens": 41})

    def test_over_bound_usage_or_bounds_are_refused_without_refund(self):
        _, turn = begin_turn(self.principal)
        for input_bound, output_bound in ((8001, 1500), (8000, 1501), (True, 1500)):
            with self.assertRaises(ValidationError):
                reserve_round(turn.pk, input_bound, output_bound)
        reservation = reserve_round(turn.pk)
        with self.assertRaises(ValidationError):
            reconcile_round(
                reservation.pk,
                {"authority": "local_fake", "input_tokens": 8001, "output_tokens": 100},
            )
        self.assertEqual(DailyBudget.objects.get().units, 14000)

    def test_authoritative_late_usage_reconciles_original_tariff_after_timeout(self):
        _, turn = begin_turn(self.principal)
        reservation = reserve_round(turn.pk)
        AssistantTurn.objects.filter(pk=turn.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertFalse(finish_turn(turn.pk, "fallback"))
        changed = {**FIXTURE_ACCOUNTING, "input_token_units": 3, "output_token_units": 9}
        with override_settings(ASSISTANT_ACCOUNTING=changed):
            reconcile_round(
                reservation.pk,
                {"authority": "local_fake", "input_tokens": 100, "output_tokens": 50},
            )
        self.assertEqual(DailyBudget.objects.get().units, 300)

    def test_round_limit_and_cumulative_session_input_limit(self):
        session, turn = begin_turn(self.principal)
        reserve_round(turn.pk)
        reserve_round(turn.pk)
        self.assert_code("assistant_round_limit", lambda: reserve_round(turn.pk))
        finish_turn(turn.pk, "fallback")
        _, second = begin_turn(self.principal, session.pk)
        reserve_round(second.pk)
        reserve_round(second.pk)
        finish_turn(second.pk, "fallback")
        _, third = begin_turn(self.principal, session.pk)
        reserve_round(third.pk)
        self.assert_code("assistant_token_limit", lambda: reserve_round(third.pk))
        session.refresh_from_db()
        self.assertEqual((session.input_tokens, session.output_tokens), (40000, 7500))

    def test_cumulative_session_output_limit_is_separate(self):
        session, turn = begin_turn(self.principal)
        AssistantSession.objects.filter(pk=session.pk).update(output_tokens=7000)
        self.assert_code("assistant_token_limit", lambda: reserve_round(turn.pk))
        self.assertFalse(DailyBudget.objects.exists())

    def test_simulated_budget_is_precharged_before_work_and_does_not_overshoot(self):
        _, turn = begin_turn(self.principal)
        with override_settings(
            ASSISTANT_ACCOUNTING={**FIXTURE_ACCOUNTING, "daily_budget_units": 14000}
        ):
            reserve_round(turn.pk)
            self.assert_code("assistant_budget", lambda: reserve_round(turn.pk))
        self.assertEqual(DailyBudget.objects.get().units, 14000)
        self.assertEqual(turn.reservations.count(), 1)

    def test_timeout_cannot_save_selection_or_start_another_round(self):
        session, turn = begin_turn(self.principal)
        AssistantTurn.objects.filter(pk=turn.pk).update(
            deadline_at=timezone.now() - timedelta(seconds=1)
        )
        self.assertFalse(finish_turn(turn.pk, "suggested", [{"model": "camera", "quantity": 1}]))
        self.assert_code("assistant_turn_expired", lambda: reserve_round(turn.pk))
        session.refresh_from_db()
        self.assertEqual(session.selection, [])
