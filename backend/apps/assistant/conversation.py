"""Validated project facts and deterministic decisions for the Groq catalog flow."""

import re
import unicodedata
from datetime import date
from decimal import Decimal

from apps.accounts.operating import current_operating_version
from apps.catalog.models import Category
from apps.catalog.queries import model_cards, published_models, published_packages
from apps.catalog.validation import search_key

from . import setups
from .adapter import AdapterFailure
from .context import PERIOD, start_new_project

BUDGET = re.compile(
    r"(?:(?:ميزاني(?:ة|ه|تي|تنا)|budget)\s*(?:is|of|=|:|حدها|بحدود)?|(?P<cap>up to|at most))"
    r"\s*(?P<prefix>[$€£]|[A-Z]{3}\b)?\s*(?P<amount>\d{1,7}(?:[.٫]\d{1,6})?)"
    r"(?!\d|[.,٫-]\d)\s*(?P<unit>دولار|شيكل|يورو|دينار|[$€£]|usd|eur|ils|gbp|jod|cad|aed"
    r"|sar|shekels?|euros?|pounds?|dollars?\b|(?-i:[A-Z]{3})\b)?", re.I,
)
UNITS = {
    "دولار": "USD", "$": "USD", "شيكل": "ILS", "يورو": "EUR", "€": "EUR", "£": "GBP",
    "DOLLAR": "USD", "DOLLARS": "USD", "SHEKEL": "ILS", "SHEKELS": "ILS",
    "EURO": "EUR", "EUROS": "EUR",
}


DATE_FIELD = re.compile(
    r"\b(?P<start>pick[ -]?up|start|collect|(?:ال)?استلام|استلم|بداية|البداية)\b"
    r"|\b(?P<end>return|drop[ -]?off|end|(?:ال)?ارجاع|ارجع(?:ها|ه)?|نهاية|النهاية)\b",
)


def rental_change(text, current=None):
    # Input has passed the same redaction as the brief, with ISO date tokens preserved.
    text = "".join(str(unicodedata.decimal(c, c)) for c in text)
    found = PERIOD.findall(text)
    change = {}
    if len(found) == 1 and current and "start_date" in current:
        # Bind a single labelled date to just that endpoint, preserving the other.
        prefix = search_key(text.partition(found[0])[0])
        labels = list(DATE_FIELD.finditer(prefix))
        if labels:
            if labels[-1].lastgroup == "start":
                found.append(current["end_date"])
            else:
                found.insert(0, current["start_date"])
    if found:
        try:
            if len(found) != 2 or date.fromisoformat(found[0]) > date.fromisoformat(found[1]):
                return {}, "dates_required"
        except ValueError:
            return {}, "dates_required"
        change.update(start_date=found[0], end_date=found[1])
    amounts = [match for match in BUDGET.finditer(PERIOD.sub("", text))
               if not match["cap"] or match["prefix"] or match["unit"]]
    if amounts:
        version = current_operating_version()
        currency = version.configuration.get("currency") if version else None
        if not currency or len(amounts) != 1:
            return change, "budget_unclear"
        match = amounts[0]
        for unit in (match["prefix"], match["unit"]):
            if unit and UNITS.get(unit.upper(), unit.upper()) != currency["code"]:
                return change, "currency_mismatch"
        amount = Decimal(match["amount"].replace("٫", ".")) * 10 ** currency["exponent"]
        if amount != int(amount) or amount > 2147483647:
            return change, "budget_unclear"
        exponent = currency["exponent"]
        change.update(
            budget_minor=int(amount), currency=currency["code"],
            budget_text=format(Decimal(int(amount)).scaleb(-exponent), f".{exponent}f"),
        )
    return change, None


def details_only(text):
    remaining = search_key(BUDGET.sub("", PERIOD.sub("", text)))
    return not re.sub(r"\b(?:من|الي|لغاية|حتي|و|from|to|until|and|through)\b|[\W_]", "", remaining)


def categories():
    rows = Category.objects.filter(pk__in=published_models().values("category_id"))
    return {
        slug: [labels.get(lang, "")[:45] for lang in ("ar", "en")]
        for slug, labels in rows.order_by("slug").values_list("slug", "labels")[:16]
    }


QUESTIONS = {
    "task": (
        ("شو حابب تنجز؟ احكي لي عن الشغلة أو سمّي المعدّة اللي بتدور عليها.", []),
        ("What are you working on, or which equipment are you looking for?", []),
    ),
    "event": (
        ("شو بدك تجهّز للفعالية؟", ["الصوت للفعالية", "إضاءة للفعالية", "تصوير الفعالية"]),
        ("What do you need for the event?", ["Event sound", "Event lighting", "Film the event"]),
    ),
    "filming": (
        ("أي جزء من التصوير بدك نجهّزه؟", ["الكاميرا", "إضاءة للتصوير", "تسجيل الصوت"]),
        ("What do you need for your shoot?", ["Camera", "Lighting for filming", "Record audio"]),
    ),
    "camping": (
        ("شو ناقصك للرحلة؟", ["خيمة للمبيت", "إضاءة للمخيم"]),
        ("What are you missing for the trip?", ["A tent for sleeping", "Camp lighting"]),
    ),
    "repair": (
        ("شو الخطوة اللي بدك تشتغل عليها؟", ["قص الخشب", "تثبيت الوصلات", "صنفرة السطح"]),
        ("Which step do you need help with?", ["Cut wood", "Fix joints", "Sand the surface"]),
    ),
    "separate": (
        ("خلّينا نراجع كل نوع بكمّيته. بأي معدّة وكم قطعة بدك نبدأ؟", []),
        ("Let’s check quantities separately. Which item and how many should we start with?", []),
    ),
    "quantity": (
        ("كم قطعة بدك تستأجر، ومن أي معدّة؟", []),
        ("How many units do you need, and of which item?", []),
    ),
    "unsupported": (
        ("بقدر أساعدك باختيار معدات للإيجار. شو المشروع اللي بتجهّز له؟", []),
        ("I can help you choose rental equipment. What are you preparing for?", []),
    ),
}


def clarification(code, context):
    if code in QUESTIONS:
        reply, options = QUESTIONS[code][context["language"] == "en"]
        if context.get("excluded"):
            options = []
        return {"clarify": "task", "reply": reply, "follow_ups": options}
    return {"clarify": code}


def route(plan, context):
    action = plan["action"]
    # Explicit pivots are scoped before classification. A named correction in
    # the current sector or a relative comparison should keep rental facts.
    relative = action in ("same", "alternative", "cheaper") or context.get("same_sector_reference")
    if (plan["project_changed"] and not relative and not context.get("project_changed")
            and (context.get("previous_selection") or context.get("earlier_requests"))):
        start_new_project(context)
    old = context.get("previous_selection", [])
    known = set(context["categories"])
    excluded = set(context.get("excluded", [])) & known
    excluded.update(known.intersection(plan["exclude"]))
    excluded.difference_update(plan["restore"])
    if excluded.intersection(context.get("selection_categories", ())):
        context["clear_selection"] = True
        context.pop("previous_selection", None)
        old = []
    context.update(excluded=sorted(excluded), action=action, units=plan["quantity"])
    if action == "combine":
        context["secondary_units"] = plan["alternate_quantity"]
        if not plan["alternate_query"]:
            context["action"] = action = "search"
    if action in ("alternative", "cheaper") and not old:
        if not plan["query"]:
            return clarification("task", context)
        context["action"] = action = "search"
    if action == "same" and not old and not context.get("package"):
        return clarification("task", context)
    if action in ("pickup_info", "rental_policy_info", "store_help", "unsupported", "quantity"):
        return clarification(action, context)
    if action == "specifications" and not (context["owned"] or context["required_specs"]):
        return clarification("specifications", context)
    if context.get("package"):
        return {"tool_calls": [{"name": "package", "arguments": {"package": context["package"]}}]}
    args = {}
    if context.get("sector"):
        args["sector"] = context["sector"]
    if action in setups.ROLES:
        # A specific product or explicit unit count takes precedence over a broad setup.
        named = context.get("mentioned_models", [])
        if named or context.get("query") or (plan["quantity"] and plan["query"]):
            if len(named) > 1:
                return clarification("separate", context)
            context["action"] = "search"
            if named:
                args["models"] = named
            else:
                args["query"] = context.get("query") or plan["query"]
            return {"tool_calls": [{"name": "search", "arguments": args}]}
        return {"setup": action}
    if action in ("alternative", "cheaper") and old:
        if len(old) != 1:
            return clarification("quantity", context)
        args["alternative_to"] = old[0]["model"]
        args["cheaper"] = action == "cheaper"
    elif old and (action == "same" or (
        action in ("availability", "specifications") and not plan["query"]
    )):
        if len(old) > 1 and plan["quantity"]:
            return clarification("quantity", context)
        if action == "same" and not excluded:
            return {"result": {"items": [
                {**item, "quantity": plan["quantity"] or item["quantity"]} for item in old
            ]}}
        args["models"] = [item["model"] for item in old]
    elif action in QUESTIONS:
        return clarification(action, context)
    else:
        query = plan["query"] or plan["alternate_query"] or context.get("query")
        if not query:
            return clarification("task", context)
        args.update(query=query, alternate_query=plan["alternate_query"])
        if action == "combine":
            args["combine"] = True
    return {"tool_calls": [{"name": "search", "arguments": args}]}


def alternative_catalog(catalog, slug, cheaper):
    previous = model_cards().filter(slug=slug).first()
    if not previous:
        return catalog.none()
    catalog = catalog.filter(category_id=previous.category_id, price_version__isnull=False)
    if cheaper:
        if previous.daily_minor is None:
            return catalog.none()
        catalog = catalog.filter(daily_minor__lt=previous.daily_minor)
    return catalog.exclude(pk=previous.pk)


def selection(models, results, context):
    data = results[-1]["data"]
    package = "package" in context
    rows = data["items"] if isinstance(data, dict) else data
    old = {item["model"]: item["quantity"] for item in context.get("previous_selection", [])}
    action = context["action"]
    if package:
        if not any(row["essential"] for row in rows):
            return clarification("package_required", context)
        essential = {row["model"] for row in rows if row["essential"]}
        if not essential.issubset(models):
            return clarification("package_required", context)
        base = next(row for row in rows if row["essential"])
        units = context["units"] or old.get(base["model"], 0) // base["quantity"] or 1
        if action == "cheaper":
            if not old or set(old) <= essential:
                return clarification("no_cheaper", context)
            models = essential
        items = [{"model": row["model"], "quantity": row["quantity"] * units}
                 for row in rows if row["model"] in models]
    elif action == "combine":
        selected = [row for row in rows if row["model"] in models]
        if len({row["secondary"] for row in selected}) < len(selected):
            return clarification("separate", context)
        items = [{
            "model": row["model"],
            "quantity": (context["secondary_units"] if row["secondary"] else context["units"])
            or old.get(row["model"], 1),
        } for row in selected]
        if len(items) == 1:
            context["partial"] = True
    else:
        if len(models) > 1 and len(old) < 2:
            return {"result": {
                "items": [{"model": m, "quantity": context["units"] or 1} for m in models[:3]],
                "catalog_options": True,
            }}
        quantity = context["units"]
        if action in ("cheaper", "alternative") and old:
            quantity = quantity or next(iter(old.values()))
        items = [{"model": slug, "quantity": quantity or old.get(slug, 1)} for slug in models]
    if any(not 1 <= item["quantity"] <= 100 for item in items):
        raise AdapterFailure("invalid_output")
    return {"result": {"items": items}}


def explain(response, context, models):
    ar = context["language"] == "ar"
    action = context.get("action")
    if context.get("package"):
        reason = "يشمل الاختيار مكوّنات الحزمة الأساسية." if ar else (
            "The selection includes the essential components of this kit."
        )
    elif action == "cheaper":
        reason = "أجرته اليومية أقل من الخيار السابق." if ar else (
            "Its daily rate is lower than the previous option."
        )
    elif action == "alternative":
        reason = "هذا خيار آخر من الفئة نفسها." if ar else (
            "This is another model in the same category."
        )
    elif action == "same":
        response["reply"] = "هذا تقدير اختيارك بعد التعديل." if ar else (
            "Here’s the updated estimate for your selection."
        )
        return
    else:
        reason = ""
        # Offer a separate review link, never imply a bundle price or add its optional parts.
        packs = published_packages().filter(
            current_version__components__model__slug__in=models,
            current_version__components__essential=True,
        ).order_by("slug")
        if (not context.get("excluded") and not context.get("sector")
                and not context.get("owned") and not context.get("required_specs")):
            for pack in packs[:3]:
                parts = {part["model"] for part in pack.public_components if part["essential"]}
                if parts and parts <= set(models):
                    response["related_package"] = {
                        "slug": pack.slug, "labels": pack.current_version.labels,
                    }
                    break
        if context.get("setup"):
            setups.explain(response, context, models)
            return
        if len(models) == 1:
            model = next(iter(models.values()))
            role = model.category.slug
            if role in ROLES:
                reason = ROLES[role][not ar]
            if (role == "saws" and not context.get("previous_selection")
                    and not context.get("mentioned_models")):
                response["next_question"] = (
                    "ما نوع القطعة التي تريد قصّها؟" if ar else "What are you cutting?"
                )
    if context.get("partial"):
        reason = "وجدت تطابقًا لجزء من طلبك فقط." if ar else (
            "I found a match for only part of your request."
        )
    if reason:
        response["reply"] += " " + reason


# Describe what the customer can compare, without inferring fit, stock or safety.
ROLES = {
    "lighting": (
        "للتحكم بإضاءة المشهد، راجع شدة الضوء ومصدر الطاقة في المواصفات.",
        "For scene lighting, check light output and power requirements.",
    ),
    "speakers": (
        "هذا خيار لتشغيل الصوت. راجع المداخل قبل اختيار مصدر الصوت.",
        "For sound playback, check the inputs against your audio source.",
    ),
    "tents": (
        "للمبيت، قارن السعة المذكورة في اسم الخيمة بعدد الأشخاص.",
        "For overnight shelter, compare the listed capacity with the size of your group.",
    ),
    "cameras": (
        "لتسجيل الصورة، راجع ملحقات الكاميرا وما تحتاجه للصوت والإضاءة.",
        "For filming, check included accessories and whether you need separate sound or lighting.",
    ),
    "drills": (
        "لتحضير ثقوب التثبيت مثل حوامل الرف، راجع نوع السطح واللقمة المطلوبة.",
        "For mounting holes such as shelf brackets, check the surface and required bit.",
    ),
    "saws": (
        "لقص القطع، راجع نوع المادة وعمق القطع في المواصفات.",
        "For cutting, check the material and cutting depth in the specifications.",
    ),
}


def restrict_selection(context, prior):
    """Resolve a precise subset of a selection, keeping the original model and units."""
    labels = {}
    for role, _, _ in prior:
        for label in context["categories"].get(role, []):
            key = search_key(label).removeprefix("ال")
            if not key:
                continue
            labels[key] = role
            if key.endswith("ات"):
                labels[key[:-2] + "ة"] = role
            if key.endswith("s"):
                labels[key[:-1]] = role
    if not labels:
        return None
    category = r"(?:ال|the )?(" + "|".join(map(re.escape, labels)) + ")"
    text = " ".join(re.findall(r"\w+", search_key(context["task"])))
    # Consume the entire correction. A new model, quantity or constraint needs planning.
    own = rf"(?:(?:عندي|معي|i (?:already )?(?:own|have)) {category}|{category} عندي)"
    match = re.fullmatch(
        rf"{own}(?: (?:و?بدي|احتاج|i need|just) {category}(?: بس| فقط| only)?)?", text
    )
    if not match:
        return None
    excluded = labels[match[1] or match[2]]
    wanted = labels[match[3]] if match[3] else None
    if wanted == excluded:
        return None
    remaining = {model for role, _, model in prior
                 if role != excluded and (not wanted or role == wanted)}
    if not remaining:
        return None
    context["excluded"] = sorted({*context.get("excluded", []), excluded})
    context["clear_selection"] = True
    return [item for item in context["previous_selection"] if item["model"] in remaining]
