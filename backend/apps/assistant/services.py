import json
from datetime import timedelta
from time import monotonic

from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.catalog.queries import published_models
from apps.rentals.calendar import RentalSettingsUnavailable

from . import accounting, adapter, conversation, setups
from .accounting import AssistantError
from .context import direct_guide, latest_project, minimize_text, start_new_project, task_context
from .retention import clear_guest
from .tools import (
    compatibility,
    estimate,
    grounded_reason,
    grounded_summary,
    mentioned_models,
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
        if context.get("action") in ("alternative", "cheaper"):
            code = "no_cheaper" if context["action"] == "cheaper" else "no_alternative"
            response.update(code=code, limitations=[code])
        return response
    models = public_models([item["model"] for item in items])
    fit = compatibility(models, context)
    response["compatibility"] = fit
    if fit in ("unknown", "incompatible"):
        response.update(
            status="clarification" if fit == "unknown" else "no_fit",
            code="missing_specifications" if fit == "unknown" else "incompatible",
            questions=["specifications"] if fit == "unknown" else [],
            limitations=[fit],
        )
        return response
    try:
        priced = estimate(items, context)
    except ValidationError as error:
        if response["mode"] != "groq" or not isinstance(error.detail, dict) or not (
            {"start_date", "end_date", "dates"} & set(error.detail)
        ):
            raise
        response.update(status="clarification", code="invalid_period", questions=["dates"],
                        limitations=["invalid_period"])
        return response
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
    if "verification_unavailable" in statuses and response["mode"] == "groq":
        response.update(
            status="clarification", code="availability_unknown",
            availability="verification_unavailable", limitations=["verification_unavailable"],
        )
        return response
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
            response["reply"] = grounded_summary(
                response["items"], context["language"],
            )
        if response["mode"] == "groq":
            follow_up(response, result)
            conversation.explain(response, context, models)
        if "start_date" not in context:
            response.update(questions=["dates"], limitations=["availability_not_checked"])
    return response


def published_details(context):
    """Answer detail follow-ups from the current published selection, never from model text."""
    previous = context.get("previous_selection", [])
    if len(previous) != 1:
        return None
    slug = previous[0]["model"]
    model = public_models([slug])[slug]
    if (context.get("sector") and model.category.sector.slug != context["sector"]
            or model.category.slug in context.get("excluded", [])):
        return None
    language = context["language"]
    ar = language == "ar"
    facts = []
    for part in model.public_accessories[:3]:
        if part["relation"] == "included":
            relation = "مرفق" if ar else "Included"
        else:
            relation = "للتأجير" if ar else "Rentable"
        facts.append(f'{relation}: {part["names"].get(language, part["model"])}')
    for spec in model.public_specifications[:3]:
        definition = spec["definition"]
        name = definition["labels"].get(language, definition["key"])
        facts.append(f'{name}: {spec["value"]} {definition["unit"] or ""}'.strip())
    label = model.names.get(language, slug)
    help_text = (
        "لا أقدر أؤكد وجود ملحق أو توافقه إذا لم يُذكر. تأكّد من المقر قبل الاستلام."
        if ar else "I can’t confirm unlisted accessories or compatibility. "
        "Check with the rental desk before pickup."
    )
    summary = " · ".join(facts)
    return {
        **fallback("published_details"), "status": "clarification",
        "reply": f"{label} — {summary} {help_text}".replace("—  ", "— "),
        "limitations": ["unverified_details"], "compatibility": "unknown",
    }


def verified_result(proposed, context, turn):
    with transaction.atomic():
        previous = accounting.database_timeouts()
        with connection.execute_wrapper(accounting.deadline_queries(turn.deadline_at)):
            result = checked_result(proposed, context)
        accounting.restore_database_timeouts(previous)
    return result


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
    arguments = (
        {"models": context["mentioned_models"]} if context.get("mentioned_models")
        else {"category_in": context["task"]}
    )
    if context.get("sector"):
        arguments["sector"] = context["sector"]
    search = read_tool({"name": "search", "arguments": arguments}, context, turn, "groq")
    if search["data"]:
        return {"name": "search", "data": {"items": search["data"], "catalog_options": True}}
    return None


def starting_selection(project, context, turn):
    # One bounded catalog lookup for two roles, then the usual compatibility and quote checks.
    context.update(setup=project, clear_selection=True)
    args = {"setup": project}
    if context.get("sector"):
        args["sector"] = context["sector"]
    rows = read_tool({"name": "search", "arguments": args}, context, turn, "groq")["data"]
    prior = {item["model"]: item["quantity"] for item in context.get("previous_selection", [])}
    items = [{**row, "quantity": prior.get(row["model"], 1)} for row in rows]
    return verified_result({"items": items}, context, turn)


def run_turn(context, turn, started):
    results = []
    tools_used = 0
    mode = adapter.mode()

    if mode == "groq" and (guide := direct_guide(context)):
        code, reply, starts_project, options = guide
        if starts_project:
            start_new_project(context)
        clarification = fallback(code)
        clarification.update(status="clarification", questions=["task"] if reply else [])
        if reply:
            clarification["reply"] = reply
        if options and not context.get("excluded"):
            clarification["follow_ups"] = options
        return clarification
    if mode == "groq":
        if project := setups.project_title(context):
            return starting_selection(project, context, turn)
        with transaction.atomic():
            previous = accounting.database_timeouts()
            with connection.execute_wrapper(accounting.deadline_queries(turn.deadline_at)):
                context["categories"] = conversation.categories()
                named = mentioned_models(published_models(), context["task"])
                if context.get("sector"):
                    named = named.filter(category__sector__slug=context["sector"])
                references = list(named.values_list("slug", "category__sector_id")[:5])
                if references:
                    context["mentioned_models"] = [slug for slug, _ in references]
                if previous_items := context.get("previous_selection"):
                    prior = list(published_models().filter(
                        slug__in=[item["model"] for item in previous_items]
                    ).values_list("category__slug", "category__sector_id", "slug"))
                    context["selection_categories"] = [category for category, _, _ in prior]
                    if len(references) == 1 and len(prior) == 1:
                        context["same_sector_reference"] = references[0][1] == prior[0][1]
            accounting.restore_database_timeouts(previous)
        prior_roles = set(context.get("selection_categories", []))
        if (prior_roles and prior_roles <= set(setups.ROLES["live_music"])
                and setups.event_details(context, answer=True)):
            context["setup"] = "live_music"
            return verified_result({"items": context["previous_selection"]}, context, turn)
        if context.get("previous_selection") and context.get("only_details"):
            context["action"] = "same"
            return verified_result({"items": context["previous_selection"]}, context, turn)
        if prior_roles and not context.get("package"):
            if change := conversation.restrict_selection(context, prior):
                return verified_result({"items": change}, context, turn)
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
        if mode == "groq" and isinstance(response, dict):
            if set(response) == {"plan"} and number == 1:
                response = conversation.route(response["plan"], context)
                if "setup" in response:
                    return starting_selection(response["setup"], context, turn)
            elif set(response) == {"models"} and number == 2:
                response = conversation.selection(response["models"], results, context)
            elif set(response) not in ({"refused"}, {"failure"}):
                raise adapter.AdapterFailure("invalid_output")
        if not isinstance(response, dict) or set(response) - {
            "tool_calls", "result", "refused", "clarify", "failure", "reply",
            "follow_ups",
        }:
            raise adapter.AdapterFailure("invalid_output")
        if response.get("failure"):
            raise adapter.AdapterFailure("invalid_output")
        if response.get("refused"):
            raise adapter.AdapterFailure("refused")
        if "clarify" in response and set(response) <= {"clarify", "reply", "follow_ups"}:
            question = response["clarify"]
            # When the name is unambiguous, recover the named listing before
            # asking for the type of equipment again. The picker may still
            # reject it. A specification question never becomes a verified fit.
            if (mode == "groq" and number == 1 and not context.get("package")
                    and context.get("mentioned_models")
                    and context.get("action") in {"task", "search", "same", "specifications"}
                    and question in {"task", "specifications"}
                    and not (question == "specifications" and context.get("previous_selection"))):
                tools_used += 1
                if search := category_search(context, turn):
                    results.append(search)
                    continue
            if mode == "groq" and question == "specifications":
                with transaction.atomic():
                    previous = accounting.database_timeouts()
                    with connection.execute_wrapper(accounting.deadline_queries(turn.deadline_at)):
                        details = published_details(context)
                    accounting.restore_database_timeouts(previous)
                if details:
                    return details
            code = {
                "task": "details_required",
                "dates": "dates_required",
                "specifications": "missing_specifications",
            }.get(question)
            if mode == "groq" and question in {
                "pickup_info", "rental_policy_info", "store_help", "package_required", "no_cheaper",
            }:
                return {**fallback(question), "status": "clarification"}
            if code is None:
                raise adapter.AdapterFailure("invalid_output")
            if (mode == "groq" and number == 1 and context.get("action") == "task"
                    and not tools_used and not context.get("excluded")):
                tools_used += 1
                if search := category_search(context, turn):
                    results.append(search)
                    continue
            clarification = fallback(code)
            clarification.update(status="clarification", questions=[question], limitations=[])
            if mode == "groq" and question == "task":
                if isinstance(response.get("reply"), str):
                    clarification["reply"] = response["reply"]
                follow_up(clarification, response)
            return clarification
        if "result" in response and "tool_calls" not in response:
            proposed = response["result"]
            if (mode == "groq" and results and isinstance(data := results[-1]["data"], dict)
                    and data.get("catalog_options")
                    and (not proposed["items"] or context.get("action") == "specifications")):
                proposed = {
                    "items": [
                        {"model": item["model"], "quantity": context["units"] or 1}
                        for item in data["items"][:3]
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
            result = verified_result(proposed, context, turn)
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
        if (mode == "groq" and context.get("action") == "search"
                and number == 1 and tools_used == 1 and results[-1]["data"] == []
                and (context.get("mentioned_models") or not context.get("excluded"))):
            tools_used += 1
            if search := category_search(context, turn):
                results.append(search)
        if mode == "groq" and results[-1]["data"] == []:
            return checked_result({"items": []}, context)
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
        principal, values.get("session_id"), None if mode == "groq" else context,
        deadline_at=deadline_at
    )
    if mode == "groq":
        context["excluded"] = session.context.get("excluded", [])
        if values.get("session_id") and context.get("earlier_requests"):
            if question := values.get("previous_question"):
                context["previous_question"] = minimize_text(question, 360)
        scoped_task = latest_project(values["task"])
        if scoped_task:
            context["task"] = minimize_text(scoped_task, 600)
            start_new_project(context)
        elif session.selection:
            context["previous_selection"] = session.selection[:8]
    try:
        if mode == "groq":
            message = minimize_text(scoped_task or values["task"], 600, rental_fields=True)
            change, issue = conversation.rental_change(message, context)
            if change and conversation.details_only(message):
                context["only_details"] = True
            context["rental_change"] = change
            context.update(change)
        if mode == "groq" and issue:
            response = {**fallback(issue), "status": "clarification"}
        else:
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
        if response["status"] != "fallback":
            response["rental_details"] = {
                k: context[k]
                for k in ("start_date", "end_date", "budget_minor", "currency", "budget_text")
                if k in context
            }
        if response["code"] not in {
            "review_selection", "dates_required", "budget_insufficient", "capacity_unavailable",
        } or not selection:
            clear = context.get("project_changed") or (
                response["status"] != "fallback" and (
                    context.get("clear_selection")
                    or context.get("action") in ("search", "combine", "availability")
                )
            )
            selection = [] if clear else None
    completed = accounting.finish_turn(
        turn.pk,
        response["status"],
        selection=selection,
        context={"excluded": context.get("excluded", [])} if mode == "groq" and (
            response["status"] != "fallback" or context.get("project_changed")
        ) else None,
        elapsed_ms=int((monotonic() - started) * 1000),
        scenario=scenario,
        deadline_at=turn.deadline_at,
    )
    if not completed:
        return fallback("session_ended")
    response["session_id"] = str(session.pk)
    return response
