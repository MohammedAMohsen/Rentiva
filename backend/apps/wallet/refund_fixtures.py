from apps.rentals.booking_fixtures import fund_wallet

from .models import FundingSource
from .refund_destinations import verify_refund_destination


def refund_source(owner, finance, amount, label):
    wallet = fund_wallet(owner, finance, amount)
    source = FundingSource.objects.filter(wallet=wallet).latest("id")
    destination = verify_refund_destination(
        finance,
        source.pk,
        transfer_reference=source.transfer.canonical_reference,
        payer_reference=f"payer-{label}",
        account=f"test-{label}-original",
        verification_reference=f"verified-{label}",
        reason="Trusted synthetic payer record",
        expected_version=0,
    )
    return source, destination
