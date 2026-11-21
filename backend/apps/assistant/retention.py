from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .accounting import expire_turns, lock_account, lock_accounting
from .identity import private_key
from .models import AssistantSession, AssistantTurn, QuotaBucket


def clear_sessions(queryset, now):
    # Cancel context access immediately, but the worker still owns its slot until
    # it returns or the 20-second lease ends. Cancellation is not usage evidence.
    AssistantTurn.objects.filter(session__in=queryset, status="active").update(status="ended")
    queryset.update(context={}, selection=[], ended_at=now)


@transaction.atomic
def end_session(principal, session_id):
    lock_account(principal.owner_id)
    lock_accounting()
    sessions = AssistantSession.objects.filter(
        pk=session_id,
        principal_key=principal.key,
        kind=principal.kind,
        owner_id=principal.owner_id,
    )
    exists = sessions.exists()
    clear_sessions(sessions, timezone.now())
    return exists


@transaction.atomic
def clear_guest(principal):
    lock_accounting()
    now = timezone.now()
    # A late request carrying the logged-out cookie cannot start a fresh context.
    QuotaBucket.objects.get_or_create(
        key=principal.key,
        window="revoked",
        starts_at=now.replace(hour=0, minute=0, second=0, microsecond=0),
        defaults={"expires_at": now + timedelta(hours=47)},
    )
    sessions = AssistantSession.objects.filter(
        principal_key=principal.key, kind="guest", owner__isnull=True
    )
    clear_sessions(sessions, now)


@transaction.atomic
def clear_account(owner, unlink=False):
    # Closure already owns the user lock. Reacquiring it preserves the same order for logout.
    from apps.accounts.models import User

    User.objects.select_for_update(no_key=True).get(pk=owner.pk)
    sessions = AssistantSession.objects.filter(owner=owner)
    if not sessions.exists():
        # The account lock already excludes begin/finish; ordinary logout must not
        # depend on assistant initialization when the account never used it.
        if unlink:
            AssistantTurn.objects.filter(owner=owner).update(owner=None, session=None)
            QuotaBucket.objects.filter(key=private_key("account", owner.pk)).delete()
        return
    lock_accounting()
    clear_sessions(sessions, timezone.now())
    if unlink:
        AssistantTurn.objects.filter(owner=owner).update(owner=None, session=None)
        sessions.delete()
        QuotaBucket.objects.filter(key=private_key("account", owner.pk)).delete()


@transaction.atomic
def expire_and_purge():
    lock_accounting()
    now = timezone.now()
    expire_turns(now)
    expired = AssistantSession.objects.filter(ended_at__isnull=True).filter(
        Q(last_active_at__lte=now - timedelta(minutes=30))
        | Q(created_at__lte=now - timedelta(hours=2))
    )
    context_count = expired.count()
    clear_sessions(expired, now)
    # The ten-minute sweep has one hour of headroom below the retention ceilings.
    old_sessions = AssistantSession.objects.filter(created_at__lte=now - timedelta(hours=47))
    session_count = old_sessions.count()
    old_sessions.delete()
    quota_count, _ = QuotaBucket.objects.filter(expires_at__lte=now).delete()
    telemetry_count, _ = AssistantTurn.objects.filter(
        created_at__lte=now - timedelta(days=29, hours=23)
    ).delete()
    return {
        "contexts": context_count,
        "sessions": session_count,
        "quota_rows": quota_count,
        "telemetry_rows": telemetry_count,
    }
