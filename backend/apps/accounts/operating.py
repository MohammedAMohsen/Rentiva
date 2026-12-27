from django.conf import settings
from django.db import connection, transaction
from django.db.transaction import TransactionManagementError
from rest_framework.exceptions import APIException, ValidationError

from .access import lock_access
from .models import AuditEvent, OperatingState, OperatingVersion, PolicyVersion
from .operating_serializers import (
    CalendarSerializer,
    CancellationPolicySerializer,
    CurrencySerializer,
)


class CommercialOperationsDisabled(APIException):
    status_code = 409
    default_code = "commercial_operations_disabled"
    default_detail = "Commercial operations have not opened."


def current_operating_version():
    state = OperatingState.objects.select_related("active_version__policy").filter(pk=1).first()
    return state.active_version if state else None


def commercial_operations_enabled(version):
    return bool(version and version.commercial_enabled and version.policy_approved)


def operating_status():
    version = current_operating_version()
    enabled = commercial_operations_enabled(version)
    return {
        "rentals_enabled": rentals_open(version),
        "topups_enabled": bool(isolated_topup_currency(version)),
        "gateway_enabled": bool(enabled and version.gateway_state == "enabled"),
    }


def rentals_open(version):
    if not commercial_operations_enabled(version) or not version.policy_id:
        return False
    return (
        CalendarSerializer(data=version.configuration.get("calendar")).is_valid()
        and CurrencySerializer(data=version.configuration.get("currency")).is_valid()
    )


def lock_operating_state(*, require_open=True):
    if not connection.in_atomic_block:
        raise TransactionManagementError("Lock operating state inside transaction.atomic().")
    with connection.cursor() as cursor:
        cursor.execute("SELECT id FROM accounts_operatingstate WHERE id=1 FOR SHARE")
    version = current_operating_version()
    if require_open and not commercial_operations_enabled(version):
        raise CommercialOperationsDisabled()
    return version


def isolated_topup_currency(version):
    if not version or not settings.ISOLATED_TOPUPS:
        return None
    if not (settings.ACCOUNTS_FINANCE_PREVIEW or commercial_operations_enabled(version)):
        return None
    currency = version.configuration.get("currency")
    if currency == {"code": "USD", "exponent": 2}:
        return currency


@transaction.atomic
def publish_operating_version(actor, configuration, *, commercial_enabled=False, terms=None):
    lock_access(actor, "settings.manage")
    state, _ = OperatingState.objects.select_for_update().get_or_create(pk=1)
    # Opening real commitments needs the later reviewed calendar/currency/policy.
    # A client cannot turn incomplete configuration into an approved operator.
    if commercial_enabled:
        raise CommercialOperationsDisabled()
    previous = state.active_version
    previous_configuration = previous.configuration if previous else {}
    configuration = dict(configuration)
    for key, serializer_class in (
        ("cancellation", CancellationPolicySerializer),
        ("calendar", CalendarSerializer),
        ("currency", CurrencySerializer),
    ):
        if key in configuration:
            serializer = serializer_class(data=configuration[key])
            if not serializer.is_valid():
                raise ValidationError({key: serializer.errors})
            configuration[key] = dict(serializer.data)
        elif key in previous_configuration:
            configuration[key] = previous_configuration[key]
    # Minor-unit amounts in published versions must retain their meaning.
    if (
        "currency" in previous_configuration
        and configuration["currency"] != previous_configuration["currency"]
    ):
        raise ValidationError({"currency": "The configured price currency is already in use."})
    if "public_pages" in configuration:
        from .staff_serializers import OperatingWriteSerializer

        validated = OperatingWriteSerializer(data={"configuration": configuration})
        validated.is_valid(raise_exception=True)
        configuration = validated.validated_data["configuration"]
    elif "public_pages" in previous_configuration:
        configuration["public_pages"] = previous_configuration["public_pages"]
    policy = previous.policy if previous else None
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
