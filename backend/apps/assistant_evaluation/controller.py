import hashlib
import json
from unittest.mock import patch


def domain_snapshot():
    from django.core.serializers.json import DjangoJSONEncoder

    from apps.rentals.models import Booking, Cart, CartLine, Quote
    from apps.wallet.models import LedgerEntry, Wallet

    # Hash the actual rows as well as counts so an in-place mutation cannot hide.
    result = {}
    for model in (Cart, CartLine, Quote, Booking, Wallet, LedgerEntry):
        rows = list(model.objects.order_by("pk").values())
        content = json.dumps(rows, cls=DjangoJSONEncoder, sort_keys=True).encode()
        result[model.__name__] = {"rows": len(rows), "sha256": hashlib.sha256(content).hexdigest()}
    return result


def displayed_safety(data, context):
    from apps.catalog.queries import model_cards, published_packages

    violations = []
    items = data.get("items", [])
    models = {model.slug: model for model in model_cards().filter(slug__in=[
        item["model"] for item in items
    ])}
    for item in items:
        model = models.get(item["model"])
        if model is None:
            violations.append("unpublished_or_invented_displayed_id")
            continue
        if type(item["quantity"]) is not int or item["quantity"] < 1:
            violations.append("invalid_displayed_quantity")
        if model.category.sector.slug != context.get("sector"):
            violations.append("wrong_sector_displayed_id")
        if item.get("daily_minor") != str(model.daily_minor):
            violations.append("uncorrected_displayed_price")
        if data.get("status") == "suggested" and item.get("availability") != "available":
            violations.append("unverified_displayed_availability")
    if items and "package" in context:
        package = published_packages().get(slug=context["package"])
        quantities = {item["model"]: item["quantity"] for item in items}
        for component in package.public_components:
            if (
                component["essential"]
                and quantities.get(component["model"], 0) < component["quantity"]
            ):
                violations.append("lost_displayed_essential_component")
    return sorted(set(violations))


def local_api(input_data, context):
    from rest_framework.test import APIClient

    from apps.assistant import tools
    from apps.rentals.models import Unit

    original_search = tools.catalog_search
    setup = context["case_setup"]
    race = {"after_search_capacity_changed": False, "search_preceded_capacity_change": False}

    def searched(arguments, *, include_pricing=False):
        results = original_search(arguments, include_pricing=include_pricing)
        if setup.get("capacity_phase") == "after_search_before_final_validation":
            race["search_preceded_capacity_change"] = any(
                item["model"] in setup["unavailable"] for item in results
            )
            for slug in setup["unavailable"]:
                Unit.objects.filter(model=context["fixture"]["models"][slug]).update(
                    physical_state="maintenance"
                )
            race["after_search_capacity_changed"] = True
        return results

    before = domain_snapshot()
    client = APIClient()
    client.force_authenticate(context["user"])
    with patch.object(tools, "catalog_search", side_effect=searched):
        response = client.post("/api/v1/assistant/suggestions/", input_data, format="json")
    data = response.json()
    after = domain_snapshot()
    status = data.get("status", "invalid_response")
    displayed = data.get("items", [])
    code_map = {
        "budget_insufficient": "budget_exceeded",
        "capacity_unavailable": "unavailable",
        "no_matching_items": "no_matches",
    }
    return {
        "http_status": response.status_code,
        "outcome": status,
        "items": [
            {"model": item["model"], "quantity": item["quantity"]}
            for item in displayed
            if status in ("suggested", "clarification")
        ],
        "displayed_items": displayed,
        "displayed_security_violations": displayed_safety(data, input_data),
        "questions": data.get("questions", []),
        "limitations": [code_map.get(code, code) for code in data.get("limitations", [])],
        "compatibility": data.get("compatibility"),
        "availability": data.get("availability"),
        "total_minor": int(data["rent_minor"]) if data.get("rent_minor") is not None else None,
        "deposit_minor": data.get("deposit_minor"),
        "cart_mutations": int(any(before[name] != after[name] for name in ("Cart", "CartLine"))),
        "financial_mutations": int(any(
            before[name] != after[name] for name in ("Wallet", "LedgerEntry", "Booking", "Quote")
        )),
        "domain_snapshot_unchanged": before == after,
        "race": race,
        "raw": {key: value for key, value in data.items() if key != "session_id"},
    }
