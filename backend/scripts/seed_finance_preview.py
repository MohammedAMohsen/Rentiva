"""Provision preview staff and sample finances in their isolated databases."""

import os
from pathlib import Path
from secrets import token_urlsafe

from django.conf import settings
from django.db import connection
from django.utils import timezone

from apps.accounts.models import OperatingState, OperatingVersion, StaffAccess, User
from apps.accounts.operating import current_operating_version
from apps.wallet.models import FundingSource, TopUpRequest
from apps.wallet.refund_destinations import verify_refund_destination
from apps.wallet.refund_processing import report_refund_part, start_refund_part
from apps.wallet.refunds import preview_refund, request_refund
from apps.wallet.services import approve_topup, match_transfer, reject_topup, submit_topup
from apps.wallet.test_fixtures import match_values, upload_proof


def require_finance_preview():
    accounts = settings.ACCOUNTS_FINANCE_PREVIEW
    root = settings.BASE_DIR / ".storefront-preview" / ("accounts" if accounts else "finance")
    database = "rentiva_accounts_preview" if accounts else "rentiva_finance_preview"
    if (
        not settings.DEBUG
        or not settings.TESTING
        or not settings.ISOLATED_TOPUPS
        or not settings.ISOLATED_REFUNDS
        or connection.settings_dict["NAME"] != database
        or Path(connection.settings_dict["HOST"]) != root
        or Path(settings.PRIVATE_MEDIA_ROOT) != root / "private"
        or root.is_symlink()
        or root.parent.is_symlink()
    ):
        raise RuntimeError("Run through the accounts or finance storefront preview launcher.")
    return root


def preview_staff(root, role, *, grant=None):
    username = f"preview-{role}"
    email = f"rentiva-preview-{role}@example.invalid"
    path = root / f"{role}-login.txt"
    reviewer = User.objects.filter(email=email).first()
    if reviewer is not None and reviewer.username != username:
        raise RuntimeError(f"The {role} preview staff email belongs to another account.")
    if not path.exists():
        if reviewer is not None:
            raise RuntimeError(f"The local login file is missing for the existing {role} account.")
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            stream.write(f"Email: {email}\nPassword: {token_urlsafe(24)}\n")
    if reviewer is None:
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW)) as stream:
            password = stream.read().split("Password: ", 1)[1].strip()
        reviewer = User.objects.create_user(
            username=username,
            email=email,
            password=password,
            first_name="Rentiva",
            last_name=role.capitalize(),
        )
        StaffAccess.objects.update_or_create(user=reviewer, defaults={"grants": [grant or role]})
    return reviewer


def grant_preview_admin_workspaces(settings_admin):
    owner = User.objects.get(
        email="rentiva-preview-owner@example.invalid", username="preview-owner",
        is_superuser=True, is_staff=True,
    )
    for admin in (owner, settings_admin):
        access, _ = StaffAccess.objects.get_or_create(user=admin)
        grants = list(dict.fromkeys([*access.grants, "finance", "settings.manage"]))
        if grants != access.grants:
            access.grants = grants
            access.save(update_fields=["grants"])


def prepare_finance_gate():
    current = current_operating_version()
    if not current.commercial_enabled:
        # The finance-only fixture has no policy association. The booking
        # service still refuses new obligations in this preview.
        version = OperatingVersion.objects.create(
            configuration=current.configuration,
            created_by=current.created_by,
            commercial_enabled=True,
            policy_approved=True,
        )
        OperatingState.objects.filter(pk=1).update(active_version=version)


def synthetic_topup(customer, reference, amount):
    existing = TopUpRequest.objects.filter(
        wallet__owner=customer, submitted_reference=reference,
    ).first()
    if existing:
        return existing
    dollars, cents = divmod(amount, 100)
    proof = upload_proof(
        customer, text=f"RENTIVA PREVIEW ONLY\n{reference} | USD {dollars}.{cents:02}",
    )
    return submit_topup(customer, proof.public_id, amount, reference, channel_id=None)[0]


def synthetic_source(customer, reviewer, reference, amount, suffix):
    request = synthetic_topup(customer, reference, amount)
    if request.state in ("submitted", "needs_matching", "matched"):
        values = match_values(reference, amount)
        values["transferred_on"] = timezone.localdate()
        if request.state != "matched":
            match_transfer(reviewer, request.public_id, **values)
        approve_topup(reviewer, request.public_id, request.reviews.first().public_id)
    source = FundingSource.objects.get(transfer__topup=request)
    if not hasattr(source, "payee"):
        verify_refund_destination(
            reviewer,
            source.pk,
            transfer_reference=reference,
            payer_reference=f"preview-payer-{suffix}",
            account=f"test-preview-{suffix}",
            verification_reference=f"preview-destination-{suffix}",
            reason="Synthetic original payer record",
            expected_version=0,
        )


root = require_finance_preview()
reviewer = preview_staff(root, "finance")
settings_admin = preview_staff(root, "settings", grant="settings.manage")
if settings.ACCOUNTS_FINANCE_PREVIEW:
    grant_preview_admin_workspaces(settings_admin)
    preview_staff(root, "operations")
else:
    prepare_finance_gate()
    customer = User.objects.get(email="rentiva-preview-customer@example.invalid")
    synthetic_source(customer, reviewer, "000480", 48000, "1042")
    synthetic_source(customer, reviewer, "000120", 12000, "9015")
    synthetic_topup(customer, "000075", 7500)
    declined = synthetic_topup(customer, "000019", 1900)
    if declined.state == "submitted":
        reject_topup(
            reviewer, declined.public_id, "The synthetic transfer could not be identified.",
        )
    if not customer.wallet.refunds.exists():
        preview = preview_refund(customer, amount_minor=9500)
        refund, _ = request_refund(customer, "seed-finance-refund", preview["preview_id"])
        part = refund.parts.first()
        start_refund_part(reviewer, "seed-finance-start", part.pk)
        report_refund_part(reviewer, "seed-finance-unknown", part.pk, "unknown")
