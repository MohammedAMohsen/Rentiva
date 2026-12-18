import re

from apps.catalog.validation import search_key

PROJECT_PIVOT = re.compile(
    r"(?:^|[.!?؟،,]\s*)(?:let['’]s\s+|خلينا\s+)?"
    r"(?:مشروع جديد|نغير المشروع|new project|switch to another project)\b\s*[:،,]?\s*"
    r"|^كنت\s+.+?\s+(?:الآن|الان)\s+بحاجة\s+(?:إلى|الى)\s+", re.I,
)
GREETINGS = {
    "مرحبا", "اهلا", "اهلا وسهلا", "السلام عليكم", "صباح الخير", "مساء الخير",
    "hello", "hi", "hey",
}
IDENTITY_QUESTIONS = {
    "من انت", "مين انت", "ما وظيفتك", "كيف تساعدني", "who are you", "what can you do",
}
STORE_QUESTIONS = {
    "pickup_info": (
        "اين استلم", "اين يتم الاستلام", "من وين استلم", "عنوان المقر", "وين المقر", "اين موقعكم",
        "where do i pick up", "where do i return", "pickup address",
    ),
    "rental_policy_info": (
        "شروط التاجير", "سياسة التاجير", "سياسة الارجاع", "سياسة الالغاء", "rental terms",
        "rental policy", "return policy", "cancellation policy",
    ),
    "store_help": (
        "كيف استاجر", "طريقة الحجز", "كيف احجز", "كيفية الحجز", "كيف استخدم الموقع",
        "how do i rent", "how to rent", "how do i book", "how do i use rentiva",
    ),
}
FURNITURE = {
    "السرير", "سرير", "الاثاث", "اثاث", "طاولة", "الطاولة", "كرسي", "الكرسي", "خزانة",
    "الخزانة", "bed", "furniture", "table", "chair", "cabinet",
}
REPAIR = {
    "ترميم", "اصلاح", "اصلح", "تجديد", "تصميم", "repair", "restore", "renovate", "redesign",
}
OPERATIONS = {
    "قص", "قطع", "ثقب", "حفر", "صنفرة", "طلاء", "تثبيت", "cut", "saw", "drill", "sand",
    "paint", "fasten",
}
HOME_PROJECT = re.compile(
    r"(?:(?:عندي|لدي|احتاج مساعد[هة] في) )?"
    r"(?:اعمال (?:يدوي[هة]|صيان[هة])|شغل يدوي|تصليحات|صيان[هة]) (?:بسيط[هة]? )?"
    r"(?:(?:في |ب)?(?:البيت|المنزل))(?: يا ولد| الولد| يا اخي)?[ .،!؟?]*"
    r"|(?:i have |help me with )?(?:some )?(?:diy|repairs|handyman work) "
    r"(?:at home|around the house)[ .!?]*"
)
GUIDANCE_REQUESTS = {
    "ساعدني ماذا تقترح", "ماذا تقترح", "ما اقتراحك", "شو بتقترح", "ايش تنصحني",
    "what do you suggest", "what do you recommend", "help me choose", "i am not sure",
}
MOUNT_SHELF = re.compile(
    r"(?:(?:بدي|اريد|احتاج) )?(?:اركب|تركيب|اثبت|تثبيت) (?:رف|رفوف)(?: على (?:الحايط|الجدار))?"
    r"|(?:(?:i want to|i need to) )?mount (?:a |the )?(?:wall )?shelf"
)
OPEN_EVENT = re.compile(
    r"(?:(?:عندي|لدي) )?(?:حفل[هة]|فعالي[هة]|مناسب[هة])(?: صغير[هة])?[،, ]+"
    r"(?:و?ما قررت|لم احدد|ما حددت|مش عارف|كيف ابدا)"
    r"|(?:i have a |an? )?(?:party|event)[, ]+(?:not sure|haven't decided|where to start)"
)


PERIOD = re.compile(r"(?<![\w-])\d{4}-\d{2}-\d{2}(?![\w-])")


def minimize_text(value, limit, *, rental_fields=False):
    value = re.sub(r"https?://\S+|\b\S+@\S+\b", "[redacted]", value)
    value = re.sub(r"\beyJ[A-Za-z0-9_.-]+|\b[A-Za-z0-9_-]{32,}\b", "[redacted]", value)
    value = re.sub(r"<[^>]*>", " ", value)
    if rental_fields:
        # Delimit ISO dates only after removing links, addresses, tokens and markup.
        value = PERIOD.sub(lambda m: f"[{m.group()}]", value)

    def redact(match):
        if rental_fields and PERIOD.fullmatch(match.group()):
            return match.group()
        return "[redacted]"

    value = re.sub(r"(?<!\w)\+?\d[\d ()-]{6,}\d(?!\w)", redact, value)
    return " ".join(value.split())[:limit]


def latest_project(task):
    matches = list(PROJECT_PIVOT.finditer(task))
    if matches:
        return task[matches[-1].end():].strip() or task
    return None


def start_new_project(context):
    for key in tuple(context):
        if key not in ("task", "language", "categories", "rental_change", "mentioned_models"):
            del context[key]
    context.update(project_changed=True, owned=[], required_specs={}, query="")
    context.update(context.get("rental_change", {}))


def social_intent(text):
    text = re.sub(r"[^\w ]+", " ", search_key(text))
    text = " ".join(text.split())
    if text in IDENTITY_QUESTIONS:
        return "identity"
    # A greeting alone can include a conversational lead-in. Keep mixed tasks intact.
    lead = re.sub(r"^(?:(?:رد علي|بقولك|بقلك|قلت لك|يا زلمة|يا اخي) )+", "", text)
    return "greeting" if lead in GREETINGS else None


def direct_guide(context):
    task = search_key(context["task"]).strip(" .،!؟?")
    language = context["language"]
    social = social_intent(task)
    if social == "greeting":
        reply = "مرحبًا! أهلًا وسهلًا، كيف بقدر أساعدك؟" if language == "ar" else (
            "Hello! What project are you preparing equipment for?"
        )
        return "details_required", reply, False, []
    if social == "identity":
        reply = (
            "أنا مساعد Rentiva. احكِ لي ما الذي تريد إنجازه وسأساعدك في اختيار معدات للتأجير. "
            "يمكنني أيضًا مساعدتك في مراجعة الأجرة والتوافر بعد تحديد المعدّة."
            if language == "ar" else
            "I’m the Rentiva assistant. Tell me what you’re working on and I’ll help you "
            "choose rental equipment and check its rate and availability."
        )
        return "details_required", reply, False, []
    for code, phrases in STORE_QUESTIONS.items():
        if any(re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", task) for phrase in phrases):
            return code, "", False, []
    broad_home = bool(HOME_PROJECT.fullmatch(task))
    previous_task = (context.get("earlier_requests") or [""])[0]
    wants_guidance = task in GUIDANCE_REQUESTS and HOME_PROJECT.fullmatch(search_key(previous_task))
    if not context.get("package") and (broad_home or wants_guidance):
        if language == "ar":
            reply = (
                "إذا بدك تبدأ بمهمة بسيطة، قل لي شو حابب تغيّر في البيت. مثلاً، تركيب رف يحتاج "
                "معرفة نوع الجدار، وإصلاح قطعة خشب يبدأ بمعرفة هل تحتاج قصّها أم تثبيتها."
                if wants_guidance else
                "خلّينا نحدد أول شغلة بدك تنجزها في البيت. بدك تركّب شي على الحائط، "
                "تصلّح قطعة أثاث، أو تشتغل على الخشب؟"
            )
            options = ["بدي أركّب رف على الحائط", "بدي أصلّح قطعة أثاث", "بدي أقص قطعة خشب"]
        else:
            reply = (
                "For a shelf, start with the wall material. For furniture, decide if a joint "
                "needs fixing or a piece needs replacing. Which job sounds closest?"
                if wants_guidance else
                "What would you like to tackle first? I can help you choose tools to mount "
                "something, repair furniture, or cut a piece of wood."
            )
            options = ["Mount a wall shelf", "Repair a piece of furniture", "Cut a piece of wood"]
        return "details_required", reply, False, options
    if not context.get("package") and MOUNT_SHELF.fullmatch(task):
        if language == "ar":
            reply = "تمام، لتركيب الرف نبدأ بنوع الجدار لأن طريقة التثبيت تختلف. ممّ صُنع الجدار؟"
            options = [
                "أركّب الرف على جدار خشبي", "أركّب الرف على جدار خرساني", "مش متأكد من نوع الجدار",
            ]
        else:
            reply = "The wall material affects how you can mount the shelf. What is it made of?"
            options = [
                "Mount the shelf on wood", "Mount the shelf on concrete",
                "I’m not sure what the wall is made of",
            ]
        return "details_required", reply, False, options
    if not context.get("package") and OPEN_EVENT.fullmatch(task):
        if language == "ar":
            reply = (
                "خلّينا نبدأ بما تحتاجه في الفعالية. "
                "هل تريد تجهيز الصوت، الإضاءة، أو توثيقها بالتصوير؟"
            )
            options = ["أحتاج تجهيز الصوت للفعالية", "أحتاج إضاءة للفعالية", "أريد تصوير الفعالية"]
        else:
            reply = (
                "Which part of the event do you want to set up first: sound, lighting, or filming?"
            )
            options = ["Set up the sound", "Light the venue", "Film the event"]
        return "details_required", reply, False, options
    words = set(re.findall(r"\w+", task))
    if words & FURNITURE and words & REPAIR and not words & OPERATIONS:
        reply = (
            "في ترميم الأثاث، هل تريد قص قطع بديلة، تثبيت الوصلات، أم صنفرة السطح؟"
            if language == "ar" else
            "For the furniture repair, are you cutting replacement pieces, fixing joints, "
            "or sanding?"
        )
        options = (
            ["أريد قص قطع خشب", "أريد تثبيت الوصلات", "أريد صنفرة السطح"] if language == "ar"
            else ["Cut replacement pieces", "Fix loose joints", "Sand the surface"]
        )
        return "details_required", reply, False, options
    return None


def task_context(values, *, derive_query=True):
    default_query = " ".join(values["task"].split()[:8]) if derive_query else ""
    context = {
        "task": minimize_text(values["task"], 600),
        "language": values["language"],
        "query": minimize_text(values.get("query", default_query), 150),
        "owned": [
            {"specifications": {k: minimize_text(v, 80) for k, v in item["specifications"].items()}}
            for item in values["owned"]
        ],
        "required_specs": {k: minimize_text(v, 80) for k, v in values["required_specs"].items()},
    }
    earlier = []
    for text in values.get("earlier_requests", []):
        text = minimize_text(text, 600)
        if not text or (not derive_query and social_intent(text)):
            continue
        if not derive_query and (goal := latest_project(text)):
            earlier.append(goal)
            break
        earlier.append(text)
    if earlier:
        context["earlier_requests"] = earlier
    for key in ("sector", "package", "budget_minor", "currency"):
        if key in values:
            context[key] = values[key]
    for key in ("start_date", "end_date"):
        if key in values:
            context[key] = values[key].isoformat()
    return context
