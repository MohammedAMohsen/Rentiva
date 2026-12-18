import json
from datetime import timedelta
from time import monotonic

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from rest_framework.exceptions import APIException, PermissionDenied, ValidationError

from apps.accounts.models import User

from . import adapter
from .models import (
    AccountingLock,
    AssistantSession,
    AssistantTurn,
    DailyBudget,
    QuotaBucket,
    UsageReservation,
)


class AssistantError(APIException):
    def __init__(self, code, detail, status=503, *, limit_window=None):
        self.status_code = status
        self.limit_window = limit_window
        super().__init__({"code": code, "detail": detail})


def require_time(deadline_at):
    if timezone.now() >= deadline_at:
        raise AssistantError("assistant_turn_expired", "The local assistant turn has ended.", 409)


def database_timeouts():
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT current_setting('statement_timeout'), current_setting('lock_timeout')"
        )
        return cursor.fetchone()


def restore_database_timeouts(previous):
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT set_config('statement_timeout', %s, true), "
            "set_config('lock_timeout', %s, true)",
            previous,
        )


def deadline_queries(deadline_at):
    # Follow readiness's SQL wrapper, scoped to the caller's atomic block. Recompute
    # for every statement so waiting for multiple locks cannot renew the deadline.
    monotonic_deadline = monotonic() + max(0, (deadline_at - timezone.now()).total_seconds())

    def bounded(execute, sql, params, many, context):
        # Django must still release/roll back its savepoints after a deadline error.
        if sql.startswith(("SAVEPOINT ", "RELEASE SAVEPOINT ", "ROLLBACK TO SAVEPOINT ")):
            return execute(sql, params, many, context)
        remaining = int(
            min((deadline_at - timezone.now()).total_seconds(), monotonic_deadline - monotonic())
            * 1000
        )
        if remaining <= 0:
            raise AssistantError(
                "assistant_turn_expired", "The local assistant turn has ended.", 409
            )
        # Availability may install a smaller SQL budget inside this wrapper. Read
        # PostgreSQL's millisecond values directly; never widen that domain guard.
        execute(
            "SELECT set_config(name, LEAST(NULLIF(setting::bigint, 0), %s)::text, true) "
            "FROM pg_settings "
            "WHERE name IN ('statement_timeout', 'lock_timeout')",
            [remaining],
            False,
            context,
        )
        return execute(sql, params, many, context)

    return bounded


def accounting_config():
    mode = adapter.mode()
    if mode == "groq":
        if not settings.GROQ_API_KEY:
            raise AssistantError("assistant_unavailable", "Groq is not configured.")
        return {
            "input_token_units": 0,
            "output_token_units": 0,
            "daily_budget_units": None,
            "schema_version": "groq-qwen3.8-27b-v1",
        }
    if mode == "claude":
        budget_cents = settings.CLAUDE_ASSISTANT_DAILY_USD_CENTS
        if not settings.ANTHROPIC_API_KEY or budget_cents <= 0:
            raise AssistantError("assistant_unavailable", "Claude is not configured.")
        # Haiku 5.5 standard short-context rates in tenths of a microdollar.
        return {
            "input_token_units": 1,
            "output_token_units": 5,
            "daily_budget_units": budget_cents * 100_000,
            "schema_version": "claude-haiku-5-5-v1",
        }

    config = getattr(settings, "ASSISTANT_ACCOUNTING", None)
    if mode != "local_fake" or not isinstance(config, dict):
        raise AssistantError("assistant_unavailable", "Local assistant accounting is unavailable.")
    for name in ("input_token_units", "output_token_units", "daily_budget_units"):
        if type(config.get(name)) is not int or config[name] <= 0:
            raise AssistantError(
                "assistant_unavailable", "Local assistant accounting is unavailable."
            )
    if (
        not isinstance(config.get("schema_version"), str)
        or not 1 <= len(config["schema_version"]) <= 32
    ):
        raise AssistantError("assistant_unavailable", "Local assistant accounting is unavailable.")
    return config


def lock_account(owner_id):
    if owner_id is None:
        return None
    owner = User.objects.select_for_update(no_key=True).get(pk=owner_id)
    if not owner.is_active or owner.is_banned or owner.closed_at:
        raise PermissionDenied("This account cannot use the assistant.")
    return owner


def lock_accounting():
    # One short PostgreSQL lock covers global slots and all quota/budget changes.
    # It is always acquired after the account lock and released before tools/fake work.
    if not AccountingLock.objects.select_for_update().filter(pk=1).first():
        raise AssistantError("assistant_unavailable", "Local assistant accounting is unavailable.")


def expire_turns(now):
    # Expiring the execution lease does not refund an unknown usage reservation.
    AssistantTurn.objects.filter(finished_at__isnull=True, deadline_at__lte=now).update(
        status="timeout", finished_at=now
    )


def claim_quota(key, window, now, maximum):
    start = now.replace(second=0, microsecond=0)
    if window == "day":
        start = start.replace(hour=0, minute=0)
    bucket, _ = QuotaBucket.objects.get_or_create(
        key=key,
        window=window,
        starts_at=start,
        defaults={"expires_at": start + timedelta(hours=47)},
    )
    if bucket.turns >= maximum:
        raise AssistantError(
            "assistant_quota", "The local assistant limit was reached.", 429, limit_window=window,
        )
    bucket.turns += 1
    bucket.save(update_fields=["turns"])


def is_unmetered_groq_preview():
    return settings.DEBUG and settings.ASSISTANT_LOOPBACK_PREVIEW and adapter.mode() == "groq"


def claim_turn_quota(principal, session, now):
    if session.turn_count >= 10:
        raise AssistantError("assistant_session_limit", "Start a new task session.", 429)
    if principal.kind == "guest":
        if not principal.ip_key:
            raise AssistantError("assistant_unavailable", "Guest accounting is unavailable.")
        claim_quota(principal.key, "minute", now, 3)
        claim_quota(principal.key, "day", now, 10)
        claim_quota(principal.ip_key, "day", now, 20)
    else:
        claim_quota(principal.key, "minute", now, 5)
        claim_quota(principal.key, "day", now, 50)


def validate_context(context):
    allowed = {
        "task",
        "earlier_requests",
        "query",
        "language",
        "sector",
        "package",
        "start_date",
        "end_date",
        "budget_minor",
        "currency",
        "owned",
        "required_specs",
        "excluded",
    }
    if not isinstance(context, dict) or set(context) - allowed:
        raise ValidationError("Only minimized structured task context may be retained.")
    excluded = context.get("excluded", [])
    if not isinstance(excluded, list) or len(excluded) > 16 or any(
        not isinstance(slug, str) or len(slug) > 80 or not slug.replace(
            "-", "a"
        ).replace("_", "a").isalnum() for slug in excluded
    ):
        raise ValidationError("Only category slugs may be retained as exclusions.")
    try:
        if len(json.dumps(context, ensure_ascii=False, allow_nan=False)) > 16000:
            raise ValidationError("The local task context is too large.")
    except (TypeError, ValueError) as error:
        raise ValidationError("Invalid local task context.") from error


def begin_turn(principal, session_id=None, context=None, deadline_at=None):
    requested_at = timezone.now()
    deadline_at = min(
        deadline_at or requested_at + timedelta(seconds=20), requested_at + timedelta(seconds=20)
    )
    config = accounting_config()
    if context is not None:
        validate_context(context)
    require_time(deadline_at)
    try:
        with transaction.atomic():
            previous = database_timeouts()
            with connection.execute_wrapper(deadline_queries(deadline_at)):
                result = begin_locked_turn(principal, session_id, context, config, deadline_at)
                require_time(deadline_at)
            restore_database_timeouts(previous)
            return result
    except DatabaseError as error:
        raise AssistantError(
            "assistant_unavailable", "Local assistant accounting is unavailable."
        ) from error


def begin_locked_turn(principal, session_id, context, config, deadline_at):
    owner = lock_account(principal.owner_id)
    lock_accounting()
    require_time(deadline_at)
    now = timezone.now()
    expire_turns(now)
    if (
        principal.kind == "guest"
        and QuotaBucket.objects.filter(
            key=principal.key, window="revoked", expires_at__gt=now
        ).exists()
    ):
        raise AssistantError("assistant_session_expired", "Start a new guest identity.", 409)
    active = AssistantTurn.objects.filter(finished_at__isnull=True, deadline_at__gt=now)
    if active.count() >= 2 or active.filter(session__principal_key=principal.key).exists():
        raise AssistantError("assistant_busy", "The local assistant is busy.", 429)
    if session_id is None:
        session = AssistantSession.objects.create(
            owner=owner,
            principal_key=principal.key,
            kind=principal.kind,
            created_at=now,
            last_active_at=now,
        )
    else:
        session = AssistantSession.objects.filter(
            pk=session_id,
            principal_key=principal.key,
            kind=principal.kind,
            owner_id=principal.owner_id,
        ).first()
        if session is None or not session.active:
            raise AssistantError("assistant_session_expired", "Start a new task session.", 409)
    if not is_unmetered_groq_preview():
        claim_turn_quota(principal, session, now)
    session.turn_count += 1
    session.last_active_at = now
    if context is not None:
        session.context = context
    session.save(update_fields=["turn_count", "last_active_at", "context"])
    turn = AssistantTurn.objects.create(
        session=session,
        owner=owner,
        created_at=now,
        deadline_at=deadline_at,
        schema_version=config["schema_version"],
    )
    return session, turn


def reserve_round(turn_id, input_bound=8000, output_bound=1500, deadline_at=None):
    config = accounting_config()
    if (
        type(input_bound) is not int
        or type(output_bound) is not int
        or not 1 <= input_bound <= 8000
        or not 1 <= output_bound <= 1500
    ):
        raise ValidationError("Invalid simulated token bounds.")
    # Normal accounting is short; contention must not consume the whole turn.
    accounting_deadline = timezone.now() + timedelta(seconds=1)
    if deadline_at is not None:
        accounting_deadline = min(accounting_deadline, deadline_at)
    try:
        with transaction.atomic():
            previous = database_timeouts()
            with connection.execute_wrapper(deadline_queries(accounting_deadline)):
                initial = AssistantTurn.objects.get(pk=turn_id)
            deadline_at = min(accounting_deadline, initial.deadline_at)
            with connection.execute_wrapper(deadline_queries(deadline_at)):
                result = reserve_locked_round(
                    turn_id, initial.owner_id, config, input_bound, output_bound
                )
                require_time(deadline_at)
            restore_database_timeouts(previous)
            return result
    except DatabaseError as error:
        raise AssistantError(
            "assistant_unavailable", "Local assistant accounting is unavailable."
        ) from error


def reserve_locked_round(turn_id, owner_id, config, input_bound, output_bound):
    lock_account(owner_id)
    lock_accounting()
    now = timezone.now()
    turn = AssistantTurn.objects.select_related("session").get(pk=turn_id)
    session = turn.session
    if turn.status != "active" or turn.deadline_at <= now or not session or not session.active:
        raise AssistantError("assistant_turn_expired", "The local assistant turn has ended.", 409)
    if turn.round_count >= 2:
        raise AssistantError("assistant_round_limit", "The local round limit was reached.", 429)
    if not is_unmetered_groq_preview() and (
        session.input_tokens + input_bound > 40000 or session.output_tokens + output_bound > 8000
    ):
        raise AssistantError(
            "assistant_token_limit", "The local session token limit was reached.", 429
        )
    units = input_bound * config["input_token_units"] + output_bound * config["output_token_units"]
    budget, _ = DailyBudget.objects.get_or_create(day=now.date())
    daily_limit = config["daily_budget_units"]
    if daily_limit is not None and budget.units + units > daily_limit:
        raise AssistantError("assistant_budget", "The local assistant budget was reached.", 429)
    budget.units += units
    budget.save(update_fields=["units"])
    session.input_tokens += input_bound
    session.output_tokens += output_bound
    session.save(update_fields=["input_tokens", "output_tokens"])
    turn.round_count += 1
    turn.input_tokens += input_bound
    turn.output_tokens += output_bound
    turn.units += units
    turn.save(update_fields=["round_count", "input_tokens", "output_tokens", "units"])
    return UsageReservation.objects.create(
        turn=turn,
        budget=budget,
        input_bound=input_bound,
        output_bound=output_bound,
        input_tokens=input_bound,
        output_tokens=output_bound,
        input_token_units=config["input_token_units"],
        output_token_units=config["output_token_units"],
        units=units,
    )


def reconcile_round(reservation_id, usage=None, deadline_at=None, *, authority="local_fake"):
    if usage is None:
        return False
    if (
        not isinstance(usage, dict)
        or usage.get("authority") != authority
        or type(usage.get("input_tokens")) is not int
        or type(usage.get("output_tokens")) is not int
    ):
        raise ValidationError("Authoritative assistant usage is required.")
    # Authoritative late usage is still admissible; it cannot gain an unbounded
    # cleanup wait or turn an unknown reservation into a blind refund.
    cleanup_deadline = timezone.now() + timedelta(seconds=1)
    deadline_at = min(deadline_at or cleanup_deadline, cleanup_deadline)
    try:
        with transaction.atomic():
            previous = database_timeouts()
            with connection.execute_wrapper(deadline_queries(deadline_at)):
                result = reconcile_locked_round(reservation_id, usage)
                require_time(deadline_at)
            restore_database_timeouts(previous)
            return result
    except DatabaseError as error:
        raise AssistantError(
            "assistant_unavailable", "Local assistant accounting is unavailable."
        ) from error


def reconcile_locked_round(reservation_id, usage):
    lock_accounting()
    reservation = UsageReservation.objects.select_related("turn").get(pk=reservation_id)
    if not (
        0 <= usage["input_tokens"] <= reservation.input_bound
        and 0 <= usage["output_tokens"] <= reservation.output_bound
    ):
        raise ValidationError("Simulated usage exceeds its reserved bound.")
    if reservation.state == "reconciled":
        if (
            reservation.input_tokens != usage["input_tokens"]
            or reservation.output_tokens != usage["output_tokens"]
        ):
            raise ValidationError("This reservation already has different authoritative usage.")
        return True
    input_refund = reservation.input_tokens - usage["input_tokens"]
    output_refund = reservation.output_tokens - usage["output_tokens"]
    refund = (
        input_refund * reservation.input_token_units
        + output_refund * reservation.output_token_units
    )
    budget = DailyBudget.objects.get(pk=reservation.budget_id)
    budget.units -= refund
    budget.save(update_fields=["units"])
    turn = reservation.turn
    turn.input_tokens -= input_refund
    turn.output_tokens -= output_refund
    turn.units -= refund
    turn.save(update_fields=["input_tokens", "output_tokens", "units"])
    if turn.session_id:
        session = AssistantSession.objects.get(pk=turn.session_id)
        session.input_tokens -= input_refund
        session.output_tokens -= output_refund
        session.save(update_fields=["input_tokens", "output_tokens"])
    reservation.input_tokens = usage["input_tokens"]
    reservation.output_tokens = usage["output_tokens"]
    reservation.units -= refund
    reservation.state = "reconciled"
    reservation.save(update_fields=["input_tokens", "output_tokens", "units", "state"])
    return True


def finish_turn(
    turn_id, status, selection=None, elapsed_ms=0, scenario="default", deadline_at=None,
    context=None,
):
    accounting_deadline = timezone.now() + timedelta(seconds=1)
    if deadline_at is not None:
        accounting_deadline = min(accounting_deadline, deadline_at)
    try:
        with transaction.atomic():
            previous = database_timeouts()
            with connection.execute_wrapper(deadline_queries(accounting_deadline)):
                initial = AssistantTurn.objects.get(pk=turn_id)
            # A completed/expired worker may release its slot, but may never save
            # selection after its original deadline. Cleanup has a short grace.
            deadline_at = accounting_deadline
            if initial.deadline_at > timezone.now():
                deadline_at = min(deadline_at, initial.deadline_at)
            with connection.execute_wrapper(deadline_queries(deadline_at)):
                result = finish_locked_turn(
                    turn_id, initial.owner_id, status, selection, elapsed_ms, scenario, context
                )
                require_time(deadline_at)
            restore_database_timeouts(previous)
            return result
    except (DatabaseError, AssistantError):
        return False


def finish_locked_turn(turn_id, owner_id, status, selection, elapsed_ms, scenario, context):
    owner = (
        User.objects.select_for_update(no_key=True).get(pk=owner_id)
        if owner_id is not None
        else None
    )
    lock_accounting()
    turn = AssistantTurn.objects.select_related("session").get(pk=turn_id)
    now = timezone.now()
    session = turn.session
    if (
        turn.status != "active"
        or turn.deadline_at <= now
        or session is None
        or not session.active
        or session.owner_id != (owner.pk if owner else None)
        or (owner and (not owner.is_active or owner.is_banned or owner.closed_at))
    ):
        if turn.finished_at is None:
            turn.status = "timeout" if turn.deadline_at <= now else "ended"
            turn.finished_at = now
            turn.save(update_fields=["status", "finished_at"])
        return False
    if status not in {
        "success",
        "suggested",
        "no_fit",
        "clarification",
        "fallback",
        "invalid",
        "refused",
        "timeout",
        "unavailable",
        "failed",
    }:
        raise ValidationError("Invalid local assistant status.")
    if (
        not isinstance(scenario, str)
        or len(scenario) > 40
        or not scenario.replace("_", "").isalnum()
    ):
        raise ValidationError("Invalid local adapter scenario.")
    if selection is not None:
        if not isinstance(selection, list) or len(selection) > 20:
            raise ValidationError("Invalid validated selection.")
        for item in selection:
            if (
                not isinstance(item, dict)
                or set(item) != {"model", "quantity"}
                or not isinstance(item["model"], str)
                or len(item["model"]) > 100
                or type(item["quantity"]) is not int
                or not 1 <= item["quantity"] <= 100
            ):
                raise ValidationError("Only validated model quantities may be retained.")
    turn.status = status
    turn.finished_at = now
    turn.elapsed_ms = max(0, min(int(elapsed_ms), 20000))
    turn.scenario = scenario
    turn.save(update_fields=["status", "finished_at", "elapsed_ms", "scenario"])
    if selection is not None:
        session.selection = selection
    session.last_active_at = now
    if context is not None:
        validate_context(context)
        session.context = context
    session.save(update_fields=["selection", "last_active_at", "context"])
    return True
