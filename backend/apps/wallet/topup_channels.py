"""Version receiving instructions independently of the commercial operating gate."""

from django.db import transaction
from django.shortcuts import get_object_or_404
from rest_framework.exceptions import APIException

from apps.accounts.access import lock_access
from apps.accounts.models import AuditEvent, OperatingState
from apps.accounts.operating import CommercialOperationsDisabled

from .models import TopUpChannel

INSTITUTION = "rentiva-test"
RECEIVING_ACCOUNT = "usd-test-account"
USE_CURRENT_CHANNEL = object()


class TopUpChannelChanged(APIException):
    status_code = 409
    default_code = "topup_channel_changed"
    default_detail = "Read the current receiving instructions."


class TopUpAccountInstitutionChanged(APIException):
    status_code = 409
    default_code = "topup_account_institution_changed"
    default_detail = "This receiving account already has a stable institution code."


def current_topup_channel():
    return TopUpChannel.objects.filter(active=True).first()


def submission_channel(channel_id):
    if channel_id is USE_CURRENT_CHANNEL:
        return current_topup_channel()
    return get_object_or_404(TopUpChannel, pk=channel_id) if channel_id is not None else None


def channel_details(channel):
    return {
        "id": channel.id if channel else None,
        "institution": channel.institution if channel else INSTITUTION,
        "institution_name": channel.institution_name if channel else "Rentiva Test",
        "receiving_account": channel.receiving_account if channel else RECEIVING_ACCOUNT,
        "beneficiary": channel.beneficiary if channel else "Rentiva",
    }


@transaction.atomic
def set_topup_channel(actor, expected_channel_id, **details):
    lock_access(actor, "settings.manage")
    operating = OperatingState.objects.select_for_update().filter(pk=1).first()
    version = operating.active_version if operating else None
    if not version or version.configuration.get("currency") != {"code": "USD", "exponent": 2}:
        raise CommercialOperationsDisabled()

    previous = current_topup_channel()
    if previous and all(getattr(previous, field) == value for field, value in details.items()):
        return previous
    if expected_channel_id != (previous.pk if previous else None):
        raise TopUpChannelChanged()
    account = details["receiving_account"]
    institution = details["institution"]
    if (account == RECEIVING_ACCOUNT and institution != INSTITUTION) or (
        TopUpChannel.objects.filter(receiving_account=account).exclude(institution=institution).exists()
    ):
        raise TopUpAccountInstitutionChanged()
    if previous:
        TopUpChannel.objects.filter(pk=previous.pk).update(active=False)
    channel = TopUpChannel.objects.create(created_by=actor, **details)
    AuditEvent.objects.create(
        actor=actor, action="topup.channel_changed", object_ref=str(channel.pk),
        changes={"previous_id": str(previous.pk) if previous else None},
    )
    return channel
