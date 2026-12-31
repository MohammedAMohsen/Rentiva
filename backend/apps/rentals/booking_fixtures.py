from datetime import timedelta
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from apps.accounts.models import OperatingState, OperatingVersion, PolicyVersion, Profile
from apps.files.models import FileObject
from apps.wallet.ledger import credit_transfer
from apps.wallet.models import TopUpRequest, TransferReview, VerifiedTransfer, Wallet
from apps.wallet.test_fixtures import account

from .calendar import RentalCalendar
from .management.commands.publish_demo_calendar import DEMO_CALENDAR, DEMO_CURRENCY


def customer_fixture(name):
    customer = account(name)
    Profile.objects.filter(user=customer).update(phone="+970599000000", organization_name="Studio")
    return customer


def set_booking_gate(manager, enabled, *, policy=None, grace_minutes=None):
    state = OperatingState.objects.select_related("active_version").filter(pk=1).first()
    if policy is None and state and state.active_version_id:
        policy = state.active_version.policy
    if policy is None:
        policy = PolicyVersion.objects.create(terms={"en": "Test terms", "ar": "شروط الاختبار"})
    configuration = {"calendar": DEMO_CALENDAR, "currency": DEMO_CURRENCY}
    if grace_minutes is not None:
        configuration["cancellation"] = {"grace_minutes": grace_minutes}
    version = OperatingVersion.objects.create(
        created_by=manager,
        configuration=configuration,
        commercial_enabled=enabled,
        policy_approved=True,
        policy=policy,
    )
    OperatingState.objects.update_or_create(pk=1, defaults={"active_version": version})
    return version


def next_rental_day(offset=2):
    calendar = RentalCalendar.from_configuration({"calendar": DEMO_CALENDAR})
    day = timezone.now().astimezone(calendar.zone).date() + timedelta(days=offset)
    while not calendar.is_open(day):
        day += timedelta(days=1)
    return day


@transaction.atomic
def fund_wallet(customer, finance, amount):
    ref = uuid4().hex
    wallet, _ = Wallet.objects.get_or_create(owner=customer, currency="USD", exponent=2)
    proof = FileObject.objects.create(
        owner=customer,
        purpose=FileObject.Purpose.TRANSFER_PROOF,
        state=FileObject.State.READY,
        storage_key=f"fixture/{ref}.png",
        source_key=f"fixture/{ref}",
        expires_at=timezone.now(),
    )
    topup = TopUpRequest.objects.create(
        wallet=wallet,
        evidence=proof,
        requested_minor=amount,
        submitted_reference=ref,
        state=TopUpRequest.State.APPROVED,
        closed_at=timezone.now(),
    )
    review = TransferReview.objects.create(
        topup=topup,
        actor=finance,
        institution="fixture",
        receiving_account="0001",
        reference=ref,
        currency="USD",
        amount_minor=amount,
        matched=True,
    )
    transfer = VerifiedTransfer.objects.create(
        topup=topup,
        review=review,
        institution=review.institution,
        receiving_account=review.receiving_account,
        canonical_reference=ref,
        amount_minor=amount,
    )
    credit_transfer(wallet, finance, transfer)
    return wallet


def book(owner, ops, model, day, quantity=1):
    """Confirm a one-day phone booking the way a customer does."""
    from .booking import confirm_booking
    from .quotes import create_phone_quote

    quote = create_phone_quote(
        ops, owner.pk, day, day, [{"model": model.slug, "quantity": quantity}], {"kind": "personal"}
    )
    return confirm_booking(owner, quote.public_id, quote.revision, uuid4().hex)[0]
