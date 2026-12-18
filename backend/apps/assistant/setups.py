"""Small, reviewable starting selections for open-ended projects, never a fit guarantee."""

import re

from apps.catalog.validation import search_key

# A project describes possible roles, not a fixed package or a stock requirement.
ROLES = {
    "live_music": ("speakers", "lighting"),
    "interview": ("cameras", "lighting"),
}

# Only complete, unqualified project titles are unambiguous without interpretation.
# Leave equipment names, negation, preferences and corrections to the planner.
TITLES = {
    "live_music": re.compile(
        r"(?:حفل[هة]? (?:غنا[ء]?|غنائي[هة]?|موسيقي[هة]?)|concert|live music|live show)"
    ),
    "interview": re.compile(r"تصوير مقابل[هة]|(?:film|record) an interview"),
}
INTRO = re.compile(r"^(?:عندي|لدي|بدي اجهز|i have a|i'm planning a) ")


def project_title(context):
    if any(context.get(key) for key in (
        "query", "package", "previous_selection", "earlier_requests", "owned", "required_specs",
    )):
        return None
    title = INTRO.sub("", search_key(context["task"]).strip(" .،!؟?"))
    return next((key for key, pattern in TITLES.items() if pattern.fullmatch(title)), None)


QUESTIONS = {
    "both": ("الحفلة بقاعة ولا بالهواء الطلق؟ وكم شخص متوقّع يحضر؟",
             "Is the show indoors or outdoors, and how many people do you expect?"),
    "venue": ("الحفلة بقاعة ولا بالهواء الطلق؟", "Is the show indoors or outdoors?"),
    "audience": ("كم شخص متوقّع يحضر؟", "How many people do you expect?"),
}
INDOORS = re.compile(r"\b(?:داخل(?:ي[هة]?)?|(?:ب|في )?(?:ال)?قاع[هة]|جوا|indoors?)\b")
OUTDOORS = re.compile(r"\b(?:خارج(?:ي[هة]?)?|برا|ب?الهواء الطلق|مكان مفتوح|outdoors?|open air)\b")
AUDIENCE = re.compile(
    r"\b(?:حوالي |قراب[هة] |about |around )?[1-9]\d{0,4}\s*"
    r"(?:شخص|اشخاص|ضيف|ضيوف|واحد|حاضر|ناس|people|guests|attendees)\b"
)
BARE_NUMBER = re.compile(r"(?:حوالي |about |around )?[1-9]\d{0,4}")


def event_details(context, *, answer=False):
    """Track which details are settled, without treating audience size as rental units."""
    pending = next((key for key, pair in QUESTIONS.items()
                    if context.get("previous_question") in pair), None) if answer else None
    text = search_key(context["task"]).strip(" .،!؟?")
    text = re.sub(r"\bو(?=\d|حوالي)", "و ", text)
    inside, outside = INDOORS.search(text), OUTDOORS.search(text)
    audience = AUDIENCE.search(text)
    if answer:
        if not pending or not context.get("previous_selection") or context.get("package"):
            return False
        # Never intercept a mixed reply containing an equipment request or a correction.
        if context.get("only_details"):
            text = ""
            inside = outside = audience = None
        rest = AUDIENCE.sub("", INDOORS.sub("", OUTDOORS.sub("", text)))
        rest = re.sub(r"\b(?:في|المكان|الحفل[هة]|و?فيها|و|and|for|with)\b|[،,]", " ", rest)
        if rest.strip():
            if pending == "venue" or not BARE_NUMBER.fullmatch(rest.strip()) or audience:
                return False
            audience = True
        if (inside and outside) or not (
            inside or outside or audience or context.get("only_details")
        ):
            return False
    context["venue_known"] = pending == "audience" or bool(inside) != bool(outside)
    context["audience_known"] = pending == "venue" or bool(audience)
    return True


def explain(response, context, models):
    project = context["setup"]
    ar = context["language"] == "ar"
    found = {model.category.slug for model in models.values()}
    if project == "live_music":
        if "venue_known" not in context:
            event_details(context)
        venue, audience = context["venue_known"], context["audience_known"]
        if not (venue and audience):
            field = "audience" if venue else "venue" if audience else "both"
            response["next_question"] = QUESTIONS[field][not ar]
            if not venue:
                response["follow_ups"] = ["داخل قاعة", "بالهواء الطلق"] if ar else [
                    "Indoors", "Outdoors",
                ]
        if venue and audience:
            reply = (
                "قبل ما تعتمد العدد، تأكّد من تغطية الصوت للمكان وعدد الحضور. "
                "وتحقّق من الميكروفون وطريقة توصيله قبل الحفلة."
                if ar else "Before deciding on quantities, check sound coverage for the venue "
                "and crowd, and confirm the microphone and its connection."
            )
        else:
            reply = (
                "للغناء، بنبدأ بالصوت وإضاءة المغنّي. العدد مبدئي وبيعتمد على المكان والجمهور."
                if ar else "Start with sound and lighting for the performer. "
                "Quantities depend on the venue and crowd."
            )
    else:
        reply = (
            "للمقابلة، بنبدأ بالصورة وإضاءة الوجه. تأكّد كمان كيف رح تسجّل الصوت."
            if ar else "Start with video and lighting for the interviewee. "
            "Check how you’ll record the audio too."
        )
    missing = set(ROLES[project]) - found - set(context.get("excluded", ()))
    if context.get("excluded") and len(found) == 1:
        reply = ("استبعدت اللي ما بتحتاجه. هاد خيار مبدئي للجزء المتبقّي." if ar else
                 "I left out the excluded equipment. Here’s a starting option for the rest.")
    if missing:
        reply += (" لقيت خيار مسعّر لجزء من التجهيز فقط." if ar else
                  " I found a priced option for only part of this setup.")
    response["reply"] = reply
