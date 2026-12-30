"""Current staff grants, checked again inside sensitive transactions."""

from django.db import connection
from django.db.transaction import TransactionManagementError
from rest_framework.exceptions import PermissionDenied

from .models import StaffAccess, User

GRANTS = (
    "team.manage",
    "settings.manage",
    "catalog.manage",
    "reports.view",
    "operations",
    "operations.emergency_close",
    "support",
    "support.assign",
    "finance",
    "finance.export",
    "notifications.review",
)
MANAGER_GRANTS = ("team.manage", "settings.manage", "catalog.manage", "reports.view")


class OwnAccountRefused(PermissionDenied):
    default_code = "own_account_refused"
    default_detail = "A colleague must handle your own top-up, refund or claim."


def refuse_own_account(actor, owner_id):
    """Nobody decides about their own money, the shop owner included."""
    if actor.pk == owner_id:
        raise OwnAccountRefused()


def has_grant(user, grant):
    if not user.is_authenticated or not user.is_active or user.is_banned:
        return False
    return StaffAccess.objects.filter(user=user, grants__contains=[grant]).exists()


def lock_access(actor, grant=None, *, targets=(), owners=(), allow_closed_owners=False):
    """Hold current identity/grants until the caller's transaction commits."""
    if not connection.in_atomic_block:
        raise TransactionManagementError("Lock access inside transaction.atomic().")
    user_ids = sorted({actor.pk, *targets, *owners})
    # Shared locks let independent actions proceed. Ban/revocation writes wait;
    # sorted target locks also prevent two team editors locking each other backwards.
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT id FROM accounts_user WHERE id = ANY(%s) ORDER BY id FOR SHARE",
            [user_ids],
        )
        for user_id in user_ids:
            mode = "UPDATE" if user_id in targets else "SHARE"
            cursor.execute(
                f"SELECT id FROM accounts_staffaccess WHERE user_id = %s FOR {mode}",
                [user_id],
            )
    current = User.objects.get(pk=actor.pk)
    if not current.is_active or current.is_banned or current.closed_at:
        raise PermissionDenied("This account cannot perform this action.")
    if (
        not allow_closed_owners
        and User.objects.filter(pk__in=owners, closed_at__isnull=False).exists()
    ):
        raise PermissionDenied("This customer account is closed.")
    access = StaffAccess.objects.filter(user=current).first()
    if grant and (access is None or grant not in access.grants):
        raise PermissionDenied("This action requires an explicit staff grant.")
    return access
