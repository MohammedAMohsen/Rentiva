"""The words of every customer event, for the bell and for mail.

One function per event reads the saved facts and returns the whole document in
the active language. The booking receipt keeps its own layout, so only its short
bell text is here. Staff events are in staff_documents.py.
"""

from dataclasses import dataclass, field

from django.utils.translation import get_language, gettext, gettext_lazy

from .formatting import fact_money, local_deadline, local_time, localized
from .kinds import BOOKING_RECEIPTS


@dataclass
class Document:
    title: str
    # One sentence: the bell text, and the opening of the mail.
    summary: str
    rows: list = field(default_factory=list)
    # Each item is a dict with a title, optional lines and an optional path.
    items: list = field(default_factory=list)
    reason_label: str = ""
    reason: str = ""
    notes: list = field(default_factory=list)
    button: str = ""


TITLES = {
    "topup.submitted": gettext_lazy("We received your top-up request"),
    "topup.approved": gettext_lazy("Your top-up was approved"),
    "topup.rejected": gettext_lazy("Your top-up was not approved"),
    "topup.corrected": gettext_lazy("Your top-up was corrected"),
    "refund.requested": gettext_lazy("We received your refund request"),
    "refund.needs_consent": gettext_lazy("Your refund needs your approval"),
    "refund.plan_changed": gettext_lazy("Your refund needs your approval"),
    "refund.sent": gettext_lazy("Your refund was sent"),
    "refund.unknown": gettext_lazy("Your refund is being checked"),
    "refund.complete": gettext_lazy("Your refund is complete"),
    "refund.rejected": gettext_lazy("Your refund was returned to your wallet"),
    "booking.confirmed": gettext_lazy("Your booking is confirmed"),
    "booking.changed": gettext_lazy("Your booking was updated"),
    "booking.extended": gettext_lazy("Your rental was extended"),
    "booking.cancelled": gettext_lazy("Your booking was cancelled"),
    "booking.company_inability": gettext_lazy("Some of your equipment is unavailable"),
    "booking.no_show": gettext_lazy("Your booking was closed because it was not picked up"),
    "booking.handed_over": gettext_lazy("You received your equipment"),
    "booking.unit_returned": gettext_lazy("We received returned equipment"),
    "booking.unit_inspected": gettext_lazy("Your returned equipment was inspected"),
    "booking.late": gettext_lazy("Your equipment is late"),
    "settlement.published": gettext_lazy("A claim was opened on your booking"),
    "settlement.disputed": gettext_lazy("We received your objection"),
    "settlement.decided": gettext_lazy("Your claim was decided"),
    "reminder.pickup": gettext_lazy("Your equipment pickup is near"),
    "reminder.return_24": gettext_lazy("Your equipment is due back within a day"),
    "reminder.return_2": gettext_lazy("Your equipment is due back within two hours"),
    "reminder.objection": gettext_lazy("Today is the last day to object"),
    "support.reply": gettext_lazy("The support team replied to you"),
    "security.password_changed": gettext_lazy("Your password was changed"),
    "security.email_change_requested": gettext_lazy("Someone asked to change your email address"),
}
CLAIM_LINES = {
    "late": gettext_lazy("Late return"),
    "damaged": gettext_lazy("Damage"),
    "missing": gettext_lazy("Missing items"),
}
RESULTS = {
    "clear": gettext_lazy("Returned in good condition"),
    "damaged": gettext_lazy("Damage recorded"),
    "missing": gettext_lazy("Missing items recorded"),
}


def event_title(kind):
    return str(TITLES.get(kind, gettext_lazy("Rentiva account update")))


def name(facts):
    return localized(facts.get("names", {}), get_language(), facts.get("slug", ""))


def balance_rows(facts):
    if "available_minor" not in facts:
        return []
    return [(gettext("Available balance after this"), fact_money(facts, "available_minor"))]


def amount_row(label, facts, key):
    """A zero amount says nothing in a document, so it gets no row."""
    return [(label, fact_money(facts, key))] if facts.get(key) else []


def with_booking_number(document, facts):
    """An event saved before booking numbers existed has none to show."""
    if facts.get("booking_number"):
        document.rows = [(gettext("Booking number"), facts["booking_number"]), *document.rows]
    return document


def topup_document(kind, facts, title):
    amount = fact_money(facts, "amount_minor")
    rows = [(gettext("Top-up amount"), amount)]
    reference = (gettext("Transfer reference"), facts["reference"])
    if kind == "topup.submitted":
        summary = gettext("We are checking your transfer of %(amount)s.") % {"amount": amount}
        return Document(title, summary, [*rows, reference])
    if kind == "topup.approved":
        summary = gettext("%(amount)s was added to your balance.") % {"amount": amount}
        return Document(title, summary, [*rows, reference, *balance_rows(facts)])
    if kind == "topup.rejected":
        summary = gettext("%(amount)s was not added to your balance.") % {"amount": amount}
        return Document(
            title,
            summary,
            [*rows, reference, *balance_rows(facts)],
            reason_label=gettext("Reason"),
            reason=facts["reason"],
        )
    document = Document(
        title,
        gettext("%(amount)s was taken back from your balance.")
        % {"amount": fact_money(facts, "reversed_minor")},
        [
            *rows,
            reference,
            (gettext("Taken back"), fact_money(facts, "reversed_minor")),
            *amount_row(gettext("Not taken back"), facts, "remainder_minor"),
            *balance_rows(facts),
        ],
        reason_label=gettext("Reason for the correction"),
        reason=facts["reason"],
    )
    if facts["remainder_minor"]:
        document.notes.append(
            gettext("The part not taken back was already used. The shop may contact you about it.")
        )
    return document


REFUND_SUMMARIES = {
    "refund.requested": gettext_lazy("%(amount)s is reserved until it is sent to you."),
    "refund.needs_consent": gettext_lazy(
        "The account for %(amount)s changed, so nothing is sent until you approve it."
    ),
    "refund.sent": gettext_lazy("%(amount)s was sent. We will confirm when it arrives."),
    "refund.unknown": gettext_lazy(
        "We are checking whether %(amount)s was sent. Your money stays reserved until then."
    ),
    "refund.complete": gettext_lazy("%(amount)s was sent to your account."),
    "refund.rejected": gettext_lazy("%(amount)s is available in your wallet again."),
}


def refund_document(kind, facts, title):
    amount = fact_money(facts, "amount_minor")
    document = Document(
        title,
        REFUND_SUMMARIES[kind] % {"amount": amount},
        [(gettext("Refund amount"), amount)],
    )
    for part in facts["parts"]:
        value = part["account"]
        if len(facts["parts"]) > 1:
            value += " · " + fact_money({**facts, **part}, "amount_minor")
        document.rows.append((gettext("Destination account"), value))
    if facts.get("reference"):
        document.rows.append((gettext("Transfer reference"), facts["reference"]))
    document.rows += balance_rows(facts)
    if facts.get("reason"):
        document.reason_label, document.reason = gettext("Reason"), facts["reason"]
    if kind == "refund.needs_consent":
        document.button = gettext("Review and approve")
    return document


def refund_plan_document(kind, facts, title):
    amount = fact_money(facts, "amount_minor")
    if facts["change"] == "destination_changed":
        why = gettext("The destination account changed after you approved it.")
    else:
        why = gettext("The balance you approved it from changed.")
    return Document(
        title,
        gettext("Your refund of %(amount)s stopped. Review it and approve it again.")
        % {"amount": amount},
        [(gettext("Refund amount"), amount), *balance_rows(facts)],
        reason_label=gettext("Reason"),
        reason=why,
        button=gettext("Review and approve"),
    )


RECEIPT_SUMMARIES = {
    "booking.confirmed": gettext_lazy("Your equipment is reserved. The receipt has the details."),
    "booking.changed": gettext_lazy("The new details and their effect on your wallet are ready."),
    "booking.extended": gettext_lazy("The new return deadline is saved in your booking."),
    "booking.cancelled": gettext_lazy(
        "It was cancelled at your request. See what was returned to you."
    ),
    "booking.company_inability": gettext_lazy(
        "We could not provide part of your booking. See what changed and what was returned to you."
    ),
    "booking.no_show": gettext_lazy(
        "The pickup window passed. See what was charged and what was returned to you."
    ),
}


def booking_document(kind, facts, title):
    summary = str(RECEIPT_SUMMARIES[kind])
    if kind == "booking.company_inability" and facts.get("whole"):
        title = gettext("We could not provide your booking")
        summary = gettext("We cancelled it without a fee. See what was returned to you.")
    return Document(title, summary, balance_rows(facts))


def handover_document(kind, facts, title):
    due = local_time(facts["due_at"], facts["zone"])
    items = []
    for item in facts["items"]:
        lines = []
        if item["accessories"]:
            lines.append(
                gettext("With it: %(items)s") % {"items": gettext(", ").join(item["accessories"])}
            )
        if item["condition"]:
            lines.append(gettext("Condition: %(text)s") % {"text": item["condition"]})
        items.append({"title": name(item), "lines": lines})
    return Document(
        title,
        gettext("Return it by %(time)s.") % {"time": due},
        [
            (gettext("Return deadline"), due),
            *amount_row(gettext("Security deposit held"), facts, "deposit_minor"),
        ],
        items,
        notes=[gettext("Times are local to the rental location.")],
    )


def returned_document(kind, facts, title):
    returned = local_time(facts["returned_at"], facts["zone"])
    summary = gettext("%(name)s is back with us. We will inspect it and tell you the result.")
    return Document(
        title,
        summary % {"name": name(facts)},
        items=[
            {
                "title": name(facts),
                "lines": [gettext("Received: %(time)s") % {"time": returned}],
            }
        ],
    )


def inspected_document(kind, facts, title):
    result = str(RESULTS[facts["result"]])
    lines = [result]
    if facts["corrected"]:
        lines.append(gettext("This replaces an earlier inspection result."))
    if facts["note"]:
        lines.append(gettext("Note: %(text)s") % {"text": facts["note"]})
    if facts["released_minor"]:
        lines.append(
            gettext("Deposit released: %(amount)s")
            % {"amount": fact_money(facts, "released_minor")}
        )
    elif facts["result"] != "clear":
        lines.append(gettext("Its deposit stays held until the claim is settled."))
    return Document(
        title,
        gettext("%(name)s: %(result)s.") % {"name": name(facts), "result": result},
        balance_rows(facts) if facts["released_minor"] else [],
        [{"title": name(facts), "lines": lines}],
    )


def late_document(kind, facts, title):
    due = local_time(facts["due_at"], facts["zone"])
    lines = [gettext("Was due: %(time)s") % {"time": due}]
    if facts["daily_minor"]:
        lines.append(
            gettext("Late fee: %(amount)s for each day or part of a day, after the first hour")
            % {"amount": fact_money(facts, "daily_minor")}
        )
    return Document(
        title,
        gettext("%(name)s was due back on %(time)s. Return it or extend the rental.")
        % {"name": name(facts), "time": due},
        items=[{"title": name(facts), "lines": lines}],
    )


UNIT_DOCUMENTS = {
    "booking.unit_returned": returned_document,
    "booking.unit_inspected": inspected_document,
    "booking.late": late_document,
}


def unit_group_document(events):
    """One document for everything that happened to a booking's units together."""
    events = [event for event in events if event.facts]
    documents = [
        UNIT_DOCUMENTS[event.kind](event.kind, event.facts, event_title(event.kind))
        for event in events
    ]
    if len(documents) == 1:
        return with_booking_number(documents[0], events[0].facts)
    items = {}
    for event, document in zip(events, documents, strict=True):
        key = event.facts["allocation"]
        item = items.setdefault(key, {"title": document.items[0]["title"], "lines": []})
        item["lines"] += document.items[0]["lines"]
    kinds = {event.kind for event in events}
    if len(kinds) == 1:
        title = documents[0].title
    else:
        title = gettext("News about the equipment in your booking")
    released = [document for document in documents if document.rows]
    document = Document(
        title,
        gettext("The details of each item are below."),
        released[-1].rows if released else [],
        list(items.values()),
    )
    return with_booking_number(document, events[0].facts)


def claim_line(line, facts):
    label = f"{CLAIM_LINES[line['kind']]} · {fact_money({**facts, **line}, 'amount_minor')}"
    lines = [line["rationale"]] if line["rationale"] else []
    if line["days"]:
        daily = fact_money({**facts, "daily_minor": int(line["daily_minor"])}, "daily_minor")
        lines.append(
            gettext("Late days: %(days)s · Daily fee: %(amount)s")
            % {"days": line["days"], "amount": daily}
        )
    return {"title": label, "lines": lines}


def published_claim_document(kind, facts, title):
    total = fact_money(facts, "total_minor")
    deadline = local_deadline(facts["deadline"], facts["zone"])
    document = Document(
        gettext("The claim on your booking was updated") if facts["revised"] else title,
        gettext("The claim for %(name)s is %(amount)s. You can object until %(time)s.")
        % {"name": name(facts), "amount": total, "time": deadline},
        [
            (gettext("Equipment"), name(facts)),
            (gettext("Claim total"), total),
            *amount_row(gettext("Kept from the deposit until a decision"), facts, "held_minor"),
            *amount_row(gettext("Above the deposit"), facts, "independent_minor"),
            *amount_row(gettext("Deposit released"), facts, "released_minor"),
            (gettext("You can object until"), deadline),
            *balance_rows(facts),
        ],
        [claim_line(line, facts) for line in facts["lines"]],
        reason_label=gettext("Reason"),
        reason=facts["reason"],
        notes=[
            gettext("Nothing is charged before the objection period ends and a person decides.")
        ],
        button=gettext("Review the claim"),
    )
    return document


def disputed_claim_document(kind, facts, title):
    amount = fact_money(facts, "amount_minor")
    return Document(
        title,
        gettext("Your objection to %(amount)s is recorded. A person will review it.")
        % {"amount": amount},
        [
            (gettext("Equipment"), name(facts)),
            (gettext("Claim total"), fact_money(facts, "total_minor")),
            (gettext("Amount you object to"), amount),
            *amount_row(gettext("Deposit released"), facts, "released_minor"),
            *balance_rows(facts),
        ],
        reason_label=gettext("Your reason"),
        reason=facts["reason"],
    )


def decided_claim_document(kind, facts, title):
    assessed = fact_money(facts, "assessed_minor")
    document = Document(
        title,
        gettext("The final amount for %(name)s is %(amount)s.")
        % {"name": name(facts), "amount": assessed},
        [
            (gettext("Equipment"), name(facts)),
            (gettext("Claim total"), fact_money(facts, "total_minor")),
            (gettext("Final amount"), assessed),
            *amount_row(gettext("Taken from the deposit"), facts, "charged_minor"),
            *amount_row(gettext("Deposit released"), facts, "released_minor"),
            *amount_row(gettext("Returned from an earlier charge"), facts, "returned_minor"),
            *amount_row(gettext("Still due from you"), facts, "due_minor"),
            *balance_rows(facts),
        ],
        reason_label=gettext("Reason for the decision"),
        reason=facts["reason"],
    )
    if facts["due_minor"]:
        document.notes.append(
            gettext(
                "The amount still due is not taken from your wallet. The shop will contact you."
            )
        )
    return document


def pickup_reminder_document(kind, facts, title):
    start = local_time(facts["pickup_at"], facts["zone"])
    end = local_time(facts["pickup_ends_at"], facts["zone"])
    return Document(
        title,
        gettext("Pick up your equipment from %(start)s.") % {"start": start},
        [(gettext("Pickup starts"), start), (gettext("Pickup ends"), end)],
        notes=[gettext("Times are local to the rental location.")],
    )


def return_reminder_document(kind, facts, title):
    due = local_time(facts["due_at"], facts["zone"])
    return Document(
        title,
        gettext("Return it by %(time)s.") % {"time": due},
        [(gettext("Return deadline"), due)],
        [{"title": name(item), "lines": []} for item in facts["items"]],
        notes=[gettext("Times are local to the rental location.")],
    )


def objection_reminder_document(kind, facts, title):
    deadline = local_deadline(facts["deadline"], facts["zone"])
    total = fact_money(facts, "total_minor")
    return Document(
        title,
        gettext("You can object to the claim of %(amount)s until %(time)s.")
        % {"amount": total, "time": deadline},
        [
            (gettext("Equipment"), name(facts)),
            (gettext("Claim total"), total),
            (gettext("You can object until"), deadline),
        ],
        button=gettext("Review the claim"),
    )


WRITERS = {
    **dict.fromkeys(
        ("topup.submitted", "topup.approved", "topup.rejected", "topup.corrected"), topup_document
    ),
    **dict.fromkeys(REFUND_SUMMARIES, refund_document),
    "refund.plan_changed": refund_plan_document,
    **dict.fromkeys(BOOKING_RECEIPTS, booking_document),
    "booking.handed_over": handover_document,
    **UNIT_DOCUMENTS,
    "settlement.published": published_claim_document,
    "settlement.disputed": disputed_claim_document,
    "settlement.decided": decided_claim_document,
    "reminder.pickup": pickup_reminder_document,
    "reminder.return_24": return_reminder_document,
    "reminder.return_2": return_reminder_document,
    "reminder.objection": objection_reminder_document,
}
# Events that carry no facts say everything in one sentence.
SENTENCES = {
    "support.reply": gettext_lazy("Open your account to read the reply."),
    "security.password_changed": gettext_lazy(
        "If that was not you, reset it now and contact support."
    ),
    "security.email_change_requested": gettext_lazy(
        "If that was not you, change your password now and contact support."
    ),
}


def customer_document(event):
    title = event_title(event.kind)
    writer = WRITERS.get(event.kind)
    if writer and event.facts:
        return with_booking_number(writer(event.kind, event.facts, title), event.facts)
    # An event saved before facts existed can still name itself and open its page.
    sentence = SENTENCES.get(event.kind, gettext_lazy("Open your account for the details."))
    return Document(title, str(sentence))
