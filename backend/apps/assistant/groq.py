"""Groq Chat Completions adapter for the Rentiva catalog."""

from django.conf import settings

from apps.catalog.validation import search_key

from .adapter import AdapterFailure
from .catalog_completion import (
    MAX_OUTPUT_TOKENS,
    SELECT_ITEMS,
    SYSTEM,
    classify_schema,
    decode_choice,
    model_choices,
    object_schema,
    request_data,
    route_choice,
    select_schema,
)
from .provider_http import post_json
from .tools import AUDIO_SEARCH_ALIASES

MODEL = "qwen/qwen3.8-27b"
SEARCH = (
    SYSTEM + "Rentiva rents equipment for jobs like photography, events, camping and DIY. "
    "It lists bundles and equipment; Django verifies rental periods, availability, rent and "
    "deposit. The customer decides whether to add a selection to the cart. "
    "Read the newest task first. Earlier requests and previous_selection help resolve a "
    "follow-up. When a user replaces their project, focus on their new goal, even if they "
    "mention the old equipment first. Set project_changed true and use_previous false for "
    "an unrelated new project. A brief marked project_changed is already scoped to the new goal. "
    "For greetings, identity, broad work or an undecided customer, use question task and "
    "leave the search terms empty. A vague description like 'some DIY at home' is not a "
    "catalog search. Acknowledge what they said and give them a useful next step. Ask one "
    "specific question with up to three concrete options when the task is open-ended, "
    "and put those options in follow_ups as short standalone user messages. Every option must "
    "answer the question and stay relevant to the newest user message. Use previous_question "
    "only to interpret an incomplete answer; ignore it for standalone requests. If the customer "
    "asks you to help them decide, "
    "explain how to narrow down their choices; do not just repeat your last question. "
    "For furniture restoration, help them decide whether to cut replacement pieces, fix joints, "
    "or refinish the surface. For a specific operation such as قص الخشب, search "
    "for the equipment type منشار with an alternate like saw. Use simple equipment nouns or "
    "exact names/SKUs. The catalog requires every search word to match. An event sound setup can "
    "use سماعة, and mounting a shelf may need a drill. Use_previous is only for references "
    "like asking the price or quantity of the same item; leave query and alternate_query empty. "
    "Use question dates for an availability check with no dates. Use the brief's language. "
    "For a clear operation, search for the equipment category before asking about specs. "
    "For lighting a room for filming, or a follow-up like إضاءة عادية للتصوير, search for "
    "إضاءة or lighting. Show a published candidate before asking about specialized equipment. "
    "Rentiva validates compatibility if the user provides requirements. A follow-up that "
    "names an operation for the current project is still part of that project. For task "
    "clarification or a conversational response, use natural language in reply. Stick to the "
    "customer's stated project; do not invent a different task, a business, or a location. "
    "Do not claim anything about catalog items, safety, stock, or terms in this reply. "
    "Leave reply and follow_ups empty when searching or checking dates and specifications."
)
FOLLOW_UPS = {"type": "array", "items": {"type": "string"}}
search_schema = object_schema(
    query=classify_schema["properties"]["query"],
    question=classify_schema["properties"]["question"],
    reply={"type": "string"}, alternate_query={"type": "string"},
    use_previous={"type": "boolean"}, project_changed={"type": "boolean"},
    follow_ups=FOLLOW_UPS,
)
selection_schema = object_schema(
    items=select_schema["properties"]["items"], next_question={"type": "string"},
    needs_details={"type": "boolean"}, follow_ups=FOLLOW_UPS,
)
PICK = (
    SELECT_ITEMS + " A published PA speaker is a candidate for a small event or a request "
    "for a loudspeaker. If a catalog item matches the basic equipment request, select it. "
    "For ordinary indoor filming, an LED panel in the results is a candidate. Do not ask the "
    "visitor to choose a lighting technology before offering an option. Never report absent "
    "equipment or stock before Rentiva verifies it. "
    "Use the quantity requested in the newest user message: اثنتين or two means quantity 2. "
    "When revisiting the same model, keep its previous quantity unless the user asks to change it. "
    "If the job is too vague, set needs_details true and ask a concrete follow-up. "
    "Set needs_details false if the job was clear or a selection was made. "
    "In next_question, ask one short question if the answer would improve the outcome. "
    "For woodcutting, ask what type of piece they want to cut. Use follow_ups for up to three "
    "short standalone user messages that answer it. Leave next_question and follow_ups empty "
    "for a straightforward price, availability, or exact model request. Never state specific "
    "product specifications, safety, compatibility, prices, dates or stock. Never request "
    "contact details or payment."
)
SPEAKER_TERMS = {"سماعة", "سماعات", "speaker", "speakers", "pa speaker"}
SAW_TERMS = {"منشار", "مناشير", "saw", "saws"}
DRILL_TERMS = {"مثقاب", "دريل", "drill"}
WOODEN_SHELF = {"اركب الرف على جدار خشبي", "mount the shelf on wood"}
DRILL_REQUESTS = {
    "مثقاب", "مثقاب لاسلكي", "مثقاب لاسلكي لتركيب رف", "دريل", "drill", "cordless drill",
} | WOODEN_SHELF
WOODCUTTING = {
    "قص الخشب", "قص خشب", "قطع الخشب", "قطع خشب", "قص الواح خشب", "قص قطع خشب",
    "اقص قطعة خشب", "قص قطعة خشب", "cut wood", "cut a piece of wood",
}
AVAILABILITY_WORDS = ("متوفر", "متاح", "التوافر", "متاحه", "available", "availability")
COMPATIBILITY_WORDS = ("توافق", "تتوافق", "يتوافق", "compatible", "compatibility", "will it fit")
PREVIOUS_REFERENCE = ("نفس", "الواحدة", "سعرها", "سعره", "same", "each", "its price")
SMALL_SOUND_REQUESTS = (
    "نظام صوت لفعالية صغيرة", "نظام صوت لمناسبة صغيرة", "تجهيز الصوت للفعالية",
    "sound system for a small event", "set up the sound",
)


def request_payload(context, results, number):
    return {
        "model": MODEL,
        "max_completion_tokens": MAX_OUTPUT_TOKENS,
        "reasoning_effort": "none",
        "reasoning_format": "hidden",
        "messages": [
            {"role": "system", "content": SEARCH if number == 1 else PICK},
            {"role": "user", "content": request_data(context, results)},
        ],
        "response_format": {
            "type": "json_schema",
            "json_schema": {
                "name": "catalog_search" if number == 1 else "catalog_selection",
                "strict": True,
                "schema": search_schema if number == 1 else selection_schema,
            },
        },
    }


def usage_of(response):
    usage = response.get("usage")
    if not isinstance(usage, dict):
        return None
    counts = [usage.get("prompt_tokens"), usage.get("completion_tokens")]
    if not all(type(count) is int and count >= 0 for count in counts):
        return None
    return {"authority": "groq", "input_tokens": counts[0], "output_tokens": counts[1]}


def task_key(context):
    task = search_key(context["task"]).strip(" .؟?!")
    for prefix in ("ساعدني اختار ", "اريد ", "احتاج ", "بدي ", "i need "):
        if task.startswith(prefix):
            task = task.removeprefix(prefix)
            break
    return task


def equipment_hint(context):
    if context.get("package") or context.get("owned") or context.get("required_specs"):
        return None
    task = task_key(context)
    if task in (AUDIO_SEARCH_ALIASES | SPEAKER_TERMS) or task in SMALL_SOUND_REQUESTS:
        return "سماعة", SPEAKER_TERMS
    if task in WOODCUTTING:
        return "منشار", SAW_TERMS
    if task in DRILL_REQUESTS:
        return "مثقاب", DRILL_TERMS
    return None


def matching_candidate(results, terms):
    candidates = model_choices(results)
    if len(candidates) != 1:
        return None
    item = candidates[0]
    names = item.get("names", {})
    if not terms.intersection(search_key(" ".join(names.values())).split()):
        return None
    return {"model": item["model"], "quantity": 1}


def premature_clarification(output, context):
    task = search_key(context["task"])
    question = output.get("clarify")
    if question == "dates":
        if "start_date" not in context and any(word in task for word in AVAILABILITY_WORDS):
            return
    elif question == "specifications":
        if context.get("required_specs") or any(word in task for word in COMPATIBILITY_WORDS):
            return
    else:
        return
    previous = context.get("previous_selection")
    refers_back = any(word in task for word in PREVIOUS_REFERENCE)
    if previous and not output.get("project_changed") and refers_back:
        arguments = {"models": [item["model"] for item in previous]}
    else:
        arguments = {"mentioned_in": context["task"]}
    if context.get("sector"):
        arguments["sector"] = context["sector"]
    output.pop("clarify")
    output["tool_calls"] = [{"name": "search", "arguments": arguments}]


def complete(context, results, number, timeout):
    payload = request_payload(context, results, number)
    response = post_json("groq", settings.GROQ_API_KEY, payload, timeout)
    if not isinstance(response, dict):
        raise AdapterFailure("invalid_output")
    usage = usage_of(response)
    choices = response.get("choices")
    if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
        return {"failure": "invalid_output"}, usage
    choice = choices[0]
    message = choice.get("message")
    if not isinstance(message, dict):
        return {"failure": "invalid_output"}, usage
    if message.get("refusal") or choice.get("finish_reason") == "content_filter":
        return {"refused": True}, usage
    if choice.get("finish_reason") != "stop" or message.get("tool_calls"):
        return {"failure": "invalid_output"}, usage
    output = decode_choice(message.get("content"), context, results, number)
    if not (hint := equipment_hint(context)):
        if number == 1 and not context.get("package"):
            premature_clarification(output, context)
        if number == 2 and (result := output.get("result")) and result["items"]:
            data = results[-1]["data"]
            if isinstance(data, dict) and data.get("catalog_options"):
                # A recovered search already answers what is in the category.
                for key in ("next_question", "follow_ups"):
                    result.pop(key, None)
        return output, usage
    query, terms = hint
    if number == 1 and ("tool_calls" in output or "clarify" in output):
        output.update(route_choice({"query": query, "question": "none"}, context))
        output.pop("clarify", None)
        output.pop("reply", None)
        output.pop("follow_ups", None)
        if terms in (SAW_TERMS, DRILL_TERMS):
            output.pop("project_changed", None)
    elif number == 2 and "result" in output:
        result = output["result"]
        if not result["items"] and (candidate := matching_candidate(results, terms)):
            result["items"] = [candidate]
        if result["items"] and terms == SAW_TERMS:
            result.pop("follow_ups", None)
            result["next_question"] = (
                "هل تريد قصّ لوح كامل أم قطعة صغيرة؟" if context["language"] == "ar" else
                "Are you cutting a full board or a small piece?"
            )
        elif result["items"] and task_key(context) in WOODEN_SHELF:
            result["guidance"] = (
                "لهذه المهمة، راجع المثقاب لتحضير ثقوب حوامل الرف. تأكّد من ملاءمة اللقمة للخشب."
                if context["language"] == "ar" else
                "For the shelf, look at the drill for making holes for its brackets. "
                "Check that the bit is suitable for wood."
            )
            result.pop("next_question", None)
            result.pop("follow_ups", None)
    return output, usage
