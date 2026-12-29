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


@transaction.atomic
def ensure_demo_accounts():
    """Make every demo account usable and return the passwords that are new.

    An account whose password is not in the logins file gets a new one, so losing
    the file or using a second clone never locks the developer out.
    """
    saved = saved_logins()
    passwords = {}
    for name, is_admin, grants in DEMO_ACCOUNTS:
        email = demo_email(name)
        user = User.objects.filter(email=email).first()
        if user and email in saved:
            continue
        passwords[email] = token_urlsafe(12)
        if user:
            user.set_password(passwords[email])
            user.save(update_fields=["password"])
            continue
        user = User.objects.create_user(
            username=f"demo-{name}",
            email=email,
            password=passwords[email],
            first_name="Demo",
            last_name=name.capitalize(),
            is_staff=is_admin,
            is_superuser=is_admin,
        )
        if grants:
            StaffAccess.objects.update_or_create(user=user, defaults={"grants": sorted(grants)})
    return passwords


def saved_logins():
    """Emails with a saved password for the current database."""
    if not LOGINS_FILE.exists():
        return set()
    rows = [line.split() for line in LOGINS_FILE.read_text().splitlines()]
    return {row[1] for row in rows if row and row[0] == settings.DATABASES["default"]["NAME"]}


def save_logins(passwords):
    """Add new logins to a private file; passwords never reach the terminal or a log."""
    LOGINS_FILE.parent.mkdir(mode=0o700, exist_ok=True)
    descriptor = os.open(LOGINS_FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(descriptor, "a") as stream:
        for email, password in passwords.items():
            stream.write(f"{settings.DATABASES['default']['NAME']}  {email}  {password}\n")
