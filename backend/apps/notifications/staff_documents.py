"""The words of every staff event, and the digest that joins them."""

from datetime import date

from django.utils import formats
from django.utils.translation import gettext, gettext_lazy

from .documents import Document, name
from .formatting import fact_money, local_time
from .links import page_path

TITLES = {
    "staff.topup_waiting": gettext_lazy("A top-up is waiting for review"),
    "staff.refund_waiting": gettext_lazy("A refund is waiting to be sent"),
    "staff.refund_review_waiting": gettext_lazy("A refund account is waiting for checking"),
    "staff.refund_matching": gettext_lazy("A refund needs matching"),
    "staff.claim_disputed": gettext_lazy("A customer objected to a claim"),
    "staff.claim_due": gettext_lazy("A claim is waiting for a decision"),
    "staff.booking_confirmed": gettext_lazy("New booking"),
    "staff.booking_changed": gettext_lazy("A booking changed"),
    "staff.booking_late": gettext_lazy("Equipment is late"),
    "staff.inspection_overdue": gettext_lazy("An inspection is overdue"),
    "staff.booking_at_risk": gettext_lazy("A booking may not get its equipment"),
    "staff.booking_at_risk_urgent": gettext_lazy("A booking within a day needs your attention"),
    "staff.support_new": gettext_lazy("A conversation has no agent"),
    "staff.support_message": gettext_lazy("A customer is waiting for your reply"),
    "staff.mail_review": gettext_lazy("Mail needs review"),
    "staff.invitation_failed": gettext_lazy("A staff invitation was not delivered"),
    "staff.wallet_difference": gettext_lazy("A wallet does not match its movements"),
    "staff.grants_changed": gettext_lazy("Your staff permissions changed"),
    "staff.daily_operations": gettext_lazy("Operations for tomorrow"),
}
MONEY_SUMMARIES = {
    "staff.topup_waiting": gettext_lazy("Amount: %(amount)s."),
    "staff.refund_waiting": gettext_lazy("Amount: %(amount)s."),
    "staff.refund_review_waiting": gettext_lazy("Amount: %(amount)s."),
    "staff.refund_matching": gettext_lazy(
        "It is not known whether %(amount)s was sent. Match it with the channel record."
    ),
}
TIME_SUMMARIES = {
    "staff.booking_confirmed": (gettext_lazy("Pickup: %(time)s."), "pickup_at"),
    "staff.booking_late": (gettext_lazy("Was due: %(time)s."), "due_at"),
    "staff.inspection_overdue": (gettext_lazy("Should be inspected by: %(time)s."), "inspect_by"),
    "staff.booking_at_risk": (
        gettext_lazy(
            "Pickup: %(time)s. Its equipment is not ready for it, or the shop is closed then."
        ),
        "pickup_at",
    ),
    "staff.booking_at_risk_urgent": (
        gettext_lazy(
            "Pickup: %(time)s. Its equipment is not ready for it, or the shop is closed then."
        ),
        "pickup_at",
    ),
}
CHANGES = {
    "booking.changed": gettext_lazy("Changed. Pickup: %(time)s."),
    "booking.extended": gettext_lazy("Extended. Return: %(due)s."),
    "booking.cancelled": gettext_lazy("The customer cancelled it."),
    "booking.no_show": gettext_lazy("Closed because it was not picked up."),
}
SENTENCES = {
    "staff.support_new": gettext_lazy("Assign it to an agent."),
    "staff.support_message": gettext_lazy("Open the conversation to read it."),
}
GRANTS = {
    "team.manage": gettext_lazy("Team"),
    "settings.manage": gettext_lazy("Settings"),
    "catalog.manage": gettext_lazy("Catalog"),
    "reports.view": gettext_lazy("Reports"),
    "operations": gettext_lazy("Operations"),
    "operations.emergency_close": gettext_lazy("Emergency closure"),
    "support": gettext_lazy("Support"),
    "support.assign": gettext_lazy("Assigning conversations"),
    "finance": gettext_lazy("Finance"),
    "finance.export": gettext_lazy("Exporting finance reports"),
    "notifications.review": gettext_lazy("Mail review"),
}
SECTIONS = (
    ("pickups", gettext_lazy("Pickups tomorrow")),
    ("returns", gettext_lazy("Returns due tomorrow")),
    ("late", gettext_lazy("Late now")),
    ("at_risk", gettext_lazy("Bookings at risk")),
)
WALLET_SUBJECTS = {
    "wallet available": gettext_lazy("Available balance"),
    "wallet held": gettext_lazy("Held balance"),
    "open holds total": gettext_lazy("Total of open holds"),
    "refundable rent": gettext_lazy("Refundable rent"),
}


def summary_for(event):
    kind, facts = event.kind, event.facts
    if kind in MONEY_SUMMARIES:
        return MONEY_SUMMARIES[kind] % {"amount": fact_money(facts, "amount_minor")}
    if kind == "staff.claim_disputed":
        return gettext("%(name)s. Disputed amount: %(amount)s.") % {
            "name": name(facts),
            "amount": fact_money(facts, "amount_minor"),
        }
    if kind == "staff.claim_due":
        return gettext("%(name)s. The objection period ended. Claim total: %(amount)s.") % {
            "name": name(facts),
            "amount": fact_money(facts, "total_minor"),
        }
    if kind in TIME_SUMMARIES:
        text, key = TIME_SUMMARIES[kind]
        return text % {"time": local_time(facts[key], facts["zone"])}
    if kind == "staff.booking_changed":
        return CHANGES[facts["change"]] % {
            "time": local_time(facts["pickup_at"], facts["zone"]),
            "due": local_time(facts["due_at"], facts["zone"]),
        }
    if kind == "staff.mail_review":
        return gettext("Messages that stopped: %(count)s.") % {"count": facts["count"]}
    if kind == "staff.invitation_failed":
        return gettext("%(email)s did not receive it. Revoke it and send a new one.") % {
            "email": facts["email"]
        }
    return str(SENTENCES[kind])


def wallet_value(value, row):
    """Amounts are shown as money. A state or a record number is shown as it is."""
    if row["money"]:
        values = value if isinstance(value, list) else [value]
        return " / ".join(fact_money({**row, "value": item}, "value") for item in values)
    return str(value)


def wallet_document(event, title):
    facts = event.facts
    document = Document(
        title,
        gettext("Wallets to check: %(count)s. No balance was changed.")
        % {"count": facts["count"]},
        notes=[gettext("The check only reports. The full list is in the server log.")],
    )
    for wallet in facts["wallets"]:
        lines = []
        for row in wallet["rows"]:
            subject = str(WALLET_SUBJECTS.get(row["subject"], row["subject"]))
            row = {**row, "currency": wallet["currency"], "exponent": wallet["exponent"]}
            lines.append(
                gettext("%(subject)s: saved %(recorded)s, movements give %(expected)s")
                % {
                    "subject": subject,
                    "recorded": wallet_value(row["recorded"], row),
                    "expected": wallet_value(row["expected"], row),
                }
            )
        if wallet["unchecked"]:
            lines.append(gettext("This wallet could not be checked."))
        document.items.append(
            {"title": gettext("Wallet %(number)s") % {"number": wallet["wallet"]}, "lines": lines}
        )
    return document


def grants_document(event, title):
    def names(values):
        return gettext(", ").join(str(GRANTS.get(value, value)) for value in values)

    rows = []
    if event.facts["added"]:
        rows.append((gettext("Added"), names(event.facts["added"])))
    if event.facts["removed"]:
        rows.append((gettext("Removed"), names(event.facts["removed"])))
    return Document(
        title, gettext("A manager changed what you can do in the staff pages."), rows
    )


def summary_document(event, title):
    facts = event.facts
    day = formats.date_format(date.fromisoformat(facts["date"]), "j F Y")
    document = Document(title, day)
    counts = []
    for key, label in SECTIONS:
        section = facts[key]
        if not section["count"]:
            continue
        counts.append(f"{label}: {section['count']}")
        document.rows.append((str(label), str(section["count"])))
        document.items += [
            {
                "title": " · ".join(
                    filter(
                        None,
                        (
                            str(label),
                            row.get("booking_number"),
                            local_time(row["time"], facts["zone"]),
                        ),
                    )
                ),
                "lines": [],
                "path": f"/staff/bookings/{row['booking']}",
            }
            for row in section["rows"]
        ]
    document.summary = f"{day} — " + gettext(", ").join(counts)
    return document


FULL_DOCUMENTS = {
    "staff.wallet_difference": wallet_document,
    "staff.grants_changed": grants_document,
    "staff.daily_operations": summary_document,
}


def staff_document(event):
    title = str(TITLES[event.kind])
    writer = FULL_DOCUMENTS.get(event.kind)
    if writer:
        return writer(event, title)
    number = event.facts.get("booking_number")
    return Document(title, f"{number} · {summary_for(event)}" if number else summary_for(event))


def digest_document(events):
    """What still waits, newest work last, each with its own link."""
    items = []
    for event in events:
        document = staff_document(event)
        items.append(
            {"title": document.title, "lines": [document.summary], "path": page_path(event)}
        )
    return Document(
        gettext("Work waiting for you: %(count)s") % {"count": len(items)},
        gettext("This is what still waits for you in the staff pages."),
        items=items,
        notes=[gettext("You can stop this digest in your notification settings.")],
    )
