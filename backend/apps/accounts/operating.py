from django.db import connection, transaction
from django.db.transaction import TransactionManagementError
from rest_framework.exceptions import APIException

from .access import lock_access
from .models import AuditEvent, OperatingState, OperatingVersion, PolicyVersion


class CommercialOperationsDisabled(APIException):
    status_code = 409
    default_code = "commercial_operations_disabled"
    default_detail = "Commercial operations have not opened."


def operating_status():
    state = OperatingState.objects.select_related("active_version").filter(pk=1).first()
    version = state.active_version if state else None
    enabled = bool(version and version.commercial_enabled and version.policy_approved)
    return {
        "rentals_enabled": enabled,
        "topups_enabled": enabled,
        "gateway_enabled": bool(enabled and version.gateway_state == "enabled"),
    }


def lock_operating_state():
    if not connection.in_atomic_block:
        raise TransactionManagementError("Lock operating state inside transaction.atomic().")
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM accounts_operatingstate WHERE id=1 FOR SHARE")
    if not operating_status()["rentals_enabled"]:
        raise CommercialOperationsDisabled()


@transaction.atomic
def publish_operating_version(actor, configuration, *, commercial_enabled=False, terms=None):
    lock_access(actor, "settings.manage")
    state, _ = OperatingState.objects.select_for_update().get_or_create(pk=1)
    # Opening real commitments needs the later reviewed calendar/currency/policy.
    # A client cannot turn incomplete configuration into an approved operator.
    if commercial_enabled:
        raise CommercialOperationsDisabled()
    policy = state.active_version.policy if state.active_version_id else None
    if terms is not None and (policy is None or policy.terms != terms):
        policy = PolicyVersion.objects.create(terms=terms)
    version = OperatingVersion.objects.create(
        policy=policy,
        configuration=configuration,
        commercial_enabled=False,
        created_by=actor,
    )
    state.active_version = version
    state.save(update_fields=["active_version"])
    AuditEvent.objects.create(
        actor=actor,
        action="operating.version_published",
        object_ref=str(version.pk),
        changes={"commercial_enabled": False},
    )
    return version
