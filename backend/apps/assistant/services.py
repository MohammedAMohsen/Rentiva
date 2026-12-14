import json
from datetime import timedelta
from time import monotonic

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.rentals.calendar import RentalSettingsUnavailable

from . import accounting, adapter
from .accounting import AssistantError
from .context import direct_guide, latest_project, minimize_text, start_new_project, task_context
from .retention import clear_guest
from .tools import (
    compatibility,
    estimate,
    grounded_reason,
    grounded_summary,
    public_models,
    run_tool,
    validate_selection,
)


def fallback(code="assistant_unavailable", session_id=None):
    mode = adapter.mode()
    contract = "assistant-catalog-v1" if mode in adapter.LIVE_MODES else adapter.CONTRACT_VERSION
    return {
        "contract": contract,
        "mode": mode,
        "session_id": session_id,
        "status": "fallback",
        "code": code,
        "items": [],
        "questions": [],
        "limitations": [code],
        "compatibility": "not_applicable",
        "availability": "not_checked",
        "rent_minor": None,
        "deposit_minor": None,
        "currency": None,
        "checked_at": None,
        "search_url": "/api/v1/catalog/",
        "apply_url": "/api/v1/cart/",
        "requires_explicit_cart_request": True,
    }


def follow_up(response, values):
    for key in ("next_question", "follow_ups"):
        if values.get(key):
            response[key] = values[key]


def checked_result(result, context):
    response = fallback()
    items = validate_selection(result, context)
    response.update(status="no_fit", code="no_matching_items", limitations=["no_matching_items"])
    if not items:
        if response["mode"] == "groq":
            follow_up(response, result)
            if result.get("needs_details") and (question := response.pop("next_question", None)):
                response.update(
                    status="clarification", code="details_required", questions=["task"],
                    limitations=[], reply=question,
                )
        return response
    fit = compatibility(public_models([item["model"] for item in items]), context)
    response["compatibility"] = fit
    if fit in ("unknown", "incompatible"):
        response.update(
            status="clarification" if fit == "unknown" else "no_fit",
            code="missing_specifications" if fit == "unknown" else "incompatible",
            questions=["specifications"] if fit == "unknown" else [],
            limitations=[fit],
        )
        return response
    priced = estimate(items, context)
    response.update(priced)
    statuses = {item["availability"] for item in priced["items"]}
    available = (
        "available"
        if statuses == {"available"}
        else ("not_checked" if statuses == {"not_checked"} else "unavailable")
    )
    response["availability"] = available
    for item in response["items"]:
        item.update(compatibility=fit, reason=grounded_reason(context["language"]))
    if result.get("catalog_options") is True and response["mode"] == "groq":
        response.update(
            status="clarification", code="catalog_options", availability="not_checked",
            rent_minor=None, deposit_minor=None, limitations=[],
        )
        return response
    if response["currency"] is None or any(i["price_version"] is None for i in response["items"]):
        response.update(
            status="clarification", code="pricing_unavailable", limitations=["pricing_unavailable"]
        )
    elif "budget_minor" in context and context["currency"] != response["currency"]:
        response.update(
            status="clarification",
            code="currency_mismatch",
            questions=["currency"],
            limitations=["currency_mismatch"],
        )
    elif available == "unavailable":
        response.update(
            status="unavailable", code="capacity_unavailable", limitations=["capacity_unavailable"]
        )
    elif "budget_minor" in context and response["rent_minor"] is None:
        response.update(
            status="clarification",
            code="dates_required",
            questions=["dates"],
            limitations=["dates_required"],
        )
    elif "budget_minor" in context and int(response["rent_minor"]) > context["budget_minor"]:
        # Keep the complete package visible; never silently drop an essential item to fit a budget.
        response.update(
            status="no_fit", code="budget_insufficient", limitations=["budget_insufficient"]
        )
    else:
        response.update(status="suggested", code="review_selection", limitations=[])
        if response["mode"] in adapter.LIVE_MODES:
            response["reply"] = result.get("guidance") or grounded_summary(
                response["items"], context["language"],
            )
        if response["mode"] == "groq":
            follow_up(response, result)
        if "start_date" not in context:
            response.update(questions=["dates"], limitations=["availability_not_checked"])
    return response


def read_tool(call, context, turn, mode):
    with transaction.atomic():
        previous = accounting.database_timeouts()
        with connection.execute_wrapper(accounting.deadline_queries(turn.deadline_at)):
            data = run_tool(
                call["name"], call["arguments"], context,
                include_pricing=mode in adapter.LIVE_MODES,
            )
        accounting.restore_database_timeouts(previous)
    return {"name": call["name"], "data": data}


def category_search(context, turn):
    arguments = {"category_in": context["task"]}
    if context.get("sector"):
        arguments["sector"] = context["sector"]
    search = read_tool({"name": "search", "arguments": arguments}, context, turn, "groq")
    if search["data"]:
        return {"name": "search", "data": {"items": search["data"], "catalog_options": True}}
    return None


def run_turn(context, turn, started):
    results = []
    tools_used = 0
    mode = adapter.mode()
    category_lookup = mode == "groq" and not any(
        context.get(key) for key in ("package", "owned", "required_specs")
    ) and "budget_minor" not in context
    if mode == "groq" and (guide := direct_guide(context)):
        code, reply, starts_project, options = guide
        if starts_project:
            start_new_project(context)
        clarification = fallback(code)
        clarification.update(status="clarification", questions=["task"] if reply else [])
        if reply:
            clarification["reply"] = reply
        if options:
            clarification["follow_ups"] = options
        return clarification
    for number in (1, 2):
        remaining = 20 - (monotonic() - started)
        if remaining <= 0:
            raise adapter.AdapterFailure("timeout")
        bound = adapter.input_bound(context, results)
        if bound > 8000:
            raise adapter.AdapterFailure("input_limit")
        reservation = accounting.reserve_round(
            turn.pk, input_bound=8000, output_bound=1500, deadline_at=turn.deadline_at
        )
        remaining = 20 - (monotonic() - started)
        if remaining <= 0:
            raise adapter.AdapterFailure("timeout")
        round_started = monotonic()
        response, usage = adapter.complete(context, results, number, min(8, remaining))
        if monotonic() - started >= 20 or monotonic() - round_started >= min(8, remaining):
            raise adapter.AdapterFailure("timeout")
        try:
            output_size = len(json.dumps(response, ensure_ascii=False, allow_nan=False).encode())
        except (TypeError, ValueError):
            raise adapter.AdapterFailure("invalid_output") from None
        if output_size > 1500:
            raise adapter.AdapterFailure("output_limit")
        accounting.reconcile_round(
            reservation.pk, usage, deadline_at=turn.deadline_at, authority=mode
        )
        if not isinstance(response, dict) or set(response) - {
            "tool_calls", "result", "refused", "clarify", "failure", "reply", "project_changed",
            "follow_ups",
        }:
            raise adapter.AdapterFailure("invalid_output")
        if mode == "groq" and response.pop("project_changed", False) is True:
            start_new_project(context)
        if response.get("failure"):
            raise adapter.AdapterFailure("invalid_output")
        if response.get("refused"):
            raise adapter.AdapterFailure("refused")
        if "clarify" in response and set(response) <= {"clarify", "reply", "follow_ups"}:
            question = response["clarify"]
            code = {
                "task": "details_required",
                "dates": "dates_required",
                "specifications": "missing_specifications",
            }.get(question)
            if code is None:
                raise adapter.AdapterFailure("invalid_output")
            if category_lookup and number == 1 and question == "task":
                tools_used += 1
                if search := category_search(context, turn):
                    results.append(search)
                    continue
            clarification = fallback(code)
            clarification.update(status="clarification", questions=[question])
            if mode == "groq" and question == "task":
                if isinstance(response.get("reply"), str):
                    clarification["reply"] = response["reply"]
                follow_up(clarification, response)
            return clarification
        if "result" in response and "tool_calls" not in response:
            proposed = response["result"]
            if category_lookup and isinstance(proposed, dict) and proposed.get("items") == []:
                search = results[-1] if results and isinstance(results[-1]["data"], dict) else None
                if search is None and tools_used < 2:
                    tools_used += 1
                    search = category_search(context, turn)
                if search and search["data"].get("catalog_options"):
                    proposed = {
                        "items": [
                            {"model": item["model"], "quantity": 1}
                            for item in search["data"]["items"][:3]
                        ],
                        "catalog_options": True,
                    }
            # Final compatibility/estimate calls count toward the same bounded read allowance.
            final_reads = 2
            if context.get("package") or (
                isinstance(proposed, dict) and proposed.get("package")
            ):
                final_reads += 1
            if tools_used + final_reads > 4:
                raise adapter.AdapterFailure("tool_limit")
            with transaction.atomic():
                previous = accounting.database_timeouts()
                with connection.execute_wrapper(accounting.deadline_queries(turn.deadline_at)):
                    result = checked_result(proposed, context)
                accounting.restore_database_timeouts(previous)
            if monotonic() - started >= 20:
                raise adapter.AdapterFailure("timeout")
            return result
        calls = response.get("tool_calls")
        if not isinstance(calls, list) or not calls or len(calls) + tools_used > 2:
            raise adapter.AdapterFailure("tool_limit")
        for call in calls:
            if not isinstance(call, dict) or set(call) != {"name", "arguments"}:
                raise adapter.AdapterFailure("invalid_tool")
            results.append(read_tool(call, context, turn, mode))
            tools_used += 1
        if category_lookup and number == 1 and tools_used == 1 and results[-1]["data"] == []:
            tools_used += 1
            if search := category_search(context, turn):
                results.append(search)
    raise adapter.AdapterFailure("round_limit")


def suggest(principal, values, guest=None):
    started = monotonic()
    deadline_at = timezone.now() + timedelta(seconds=20)
    mode = adapter.mode()
    context = task_context(values, derive_query=mode != "groq")
    if guest:
        with transaction.atomic():
            previous = accounting.database_timeouts()
            with connection.execute_wrapper(accounting.deadline_queries(deadline_at)):
                clear_guest(guest)
            accounting.restore_database_timeouts(previous)
    session, turn = accounting.begin_turn(
        principal, values.get("session_id"), context, deadline_at=deadline_at
    )
    if mode == "groq":
        if values.get("session_id") and context.get("earlier_requests"):
            if question := values.get("previous_question"):
                context["previous_question"] = minimize_text(question, 360)
        if goal := latest_project(context["task"]):
            context["task"] = goal
            start_new_project(context)
        elif session.selection:
            context["previous_selection"] = session.selection[:5]
    try:
        response = run_turn(context, turn, started)
    except (adapter.AdapterFailure, ValidationError, RentalSettingsUnavailable) as error:
        # Never persist provider text or exception bodies, including malformed tool arguments.
        code = str(error) if isinstance(error, adapter.AdapterFailure) else "validation_failed"
        response = fallback(code)
    except DatabaseError:
        response = fallback("verification_unavailable")
    except AssistantError:
        accounting.finish_turn(
            turn.pk,
            "fallback",
            elapsed_ms=int((monotonic() - started) * 1000),
            deadline_at=turn.deadline_at,
        )
        raise
    scenario = mode if mode in adapter.LIVE_MODES else settings.ASSISTANT_FAKE_SCENARIO
    selection = [{"model": i["model"], "quantity": i["quantity"]} for i in response["items"]]
    if mode == "groq":
        if context.get("project_changed"):
            response["project_changed"] = True
        if response["status"] != "suggested":
            selection = [] if context.get("project_changed") else None
    completed = accounting.finish_turn(
        turn.pk,
        response["status"],
        selection=selection,
        elapsed_ms=int((monotonic() - started) * 1000),
        scenario=scenario,
        deadline_at=turn.deadline_at,
    )
    if not completed:
        return fallback("session_ended")
    response["session_id"] = str(session.pk)
    return response
