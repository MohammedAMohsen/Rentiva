"""What the local demo needs before anyone can use it: open operations and accounts."""

import os
from secrets import token_urlsafe

from django.conf import settings
from django.db import transaction

from apps.accounts.access import GRANTS
from apps.accounts.models import (
    AuditEvent,
    OperatingState,
    OperatingVersion,
    PolicyVersion,
    StaffAccess,
    User,
)
from apps.accounts.operating import rentals_open

from .management.commands.publish_demo_calendar import DEMO_CALENDAR, DEMO_CURRENCY

DEMO_TERMS = {
    "ar": "شروط تجريبية للتشغيل المحلي. لا تمثل عقداً.",
    "en": "Demo terms for local use. They are not a contract.",
}
# Name, admin access, staff grants. Separate people, so money is approved by
# someone other than the customer who sent it.
DEMO_ACCOUNTS = (
    ("owner", True, GRANTS),
    ("finance", False, ("finance",)),
    ("customer", False, ()),
)
LOGINS_FILE = settings.BASE_DIR / ".local" / "demo-logins.txt"


def demo_email(name):
    return f"demo-{name}@example.invalid"


@transaction.atomic
def open_demo_operations(actor):
    """Approve an operating version, the step a real launch takes by decision.

    Publishing settings from the staff portal closes operations again, so this
    keeps whatever was published and only reopens it.
    """
    if not settings.DEMO_MODE:
        raise RuntimeError("Only DEMO_MODE may approve operations without a launch decision.")
    state, _ = OperatingState.objects.select_for_update().get_or_create(pk=1)
    current = state.active_version
    if rentals_open(current):
        return current
    configuration = {"calendar": DEMO_CALENDAR, "currency": DEMO_CURRENCY}
    if current:
        configuration.update(current.configuration)
    policy = (current and current.policy) or PolicyVersion.objects.create(terms=DEMO_TERMS)
    version = OperatingVersion.objects.create(
        created_by=actor,
        configuration=configuration,
        policy=policy,
        commercial_enabled=True,
        policy_approved=True,
    )
    state.active_version = version
    state.save(update_fields=["active_version"])
    AuditEvent.objects.create(
        actor=actor,
        action="operating.version_published",
        object_ref=str(version.pk),
        changes={"commercial_enabled": True, "demo": True},
    )
    return version


def demo_account(name):
    # The username is fixed; the owner of the demo may change the email.
    return (
        User.objects.filter(username=f"demo-{name}").first()
        or User.objects.filter(email=demo_email(name)).first()
    )


def ensure_account(name, rows, **fields):
    """Create the account if it is missing and return its row of the logins file.

    An account whose password is not in the logins file gets a new one, so losing
    the file or using a second clone never locks the developer out.
    """
    user = demo_account(name)
    key = (settings.DATABASES["default"]["NAME"], user.email if user else demo_email(name))
    saved = user and rows.get(key)
    password = saved or token_urlsafe(12)
    if user is None:
        User.objects.create_user(
            username=f"demo-{name}", email=demo_email(name), password=password, **fields
        )
    elif not saved:
        user.set_password(password)
        user.save(update_fields=["password"])
    return {key: password}


@transaction.atomic
def ensure_demo_accounts():
    """Create the missing accounts and return the rows of the logins file."""
    rows = saved_logins()
    current = {}
    for name, is_admin, grants in DEMO_ACCOUNTS:
        is_new = demo_account(name) is None
        current |= ensure_account(
            name,
            rows,
            first_name="Demo",
            last_name=name.capitalize(),
            is_staff=is_admin,
            is_superuser=is_admin,
        )
        if is_new and grants:
            StaffAccess.objects.update_or_create(
                user=demo_account(name), defaults={"grants": sorted(grants)}
            )
    return {**current_logins(rows), **current}


def current_logins(rows):
    """Drop closed or renamed accounts of this database; other databases stay."""
    database = settings.DATABASES["default"]["NAME"]
    emails = set(
        User.objects.filter(username__startswith="demo-").values_list("email", flat=True)
    )
    return {key: value for key, value in rows.items() if key[0] != database or key[1] in emails}


def saved_logins():
    if not LOGINS_FILE.exists():
        return {}
    rows = [line.split() for line in LOGINS_FILE.read_text().splitlines()]
    return {(row[0], row[1]): row[2] for row in rows if len(row) == 3}


def save_logins(rows):
    """Replace the private logins file; passwords never reach the terminal or a log."""
    LOGINS_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    draft = LOGINS_FILE.with_suffix(".new")
    descriptor = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w") as stream:
        for (database, email), password in rows.items():
            stream.write(f"{database}  {email}  {password}\n")
    draft.replace(LOGINS_FILE)
