"""Demo wallets: transfers with a receipt picture, and refunds to their source."""

from datetime import timedelta
from io import BytesIO

from PIL import Image, ImageDraw

from apps.files.models import FileObject
from apps.wallet.models import RefundRequest, TopUpRequest, Wallet
from apps.wallet.refund_destinations import verify_refund_destination
from apps.wallet.refund_processing import match_refund_part, report_refund_part, start_refund_part
from apps.wallet.refunds import preview_refund, request_refund
from apps.wallet.services import reject_topup, review_and_approve_topup, submit_topup

from .demo_catalog import upload
from .demo_clock import at

TRANSFER_STEP = 50_000


def receipt(reference, amount_minor, day):
    image = Image.new("RGB", (900, 520), "white")
    draw = ImageDraw.Draw(image)
    lines = ("DEMO TRANSFER RECEIPT", f"Reference: {reference}",
             f"Amount: {amount_minor / 100:.2f} USD", f"Date: {day}", "Not a real payment")
    for number, line in enumerate(lines):
        draw.text((60, 60 + number * 84), line, fill="black", font_size=44)
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def submit(customer, amount_minor, moment):
    count = TopUpRequest.objects.filter(wallet__owner=customer).count()
    reference = f"{customer.username.upper()}-{count + 1:03}"
    with at(moment):
        proof = upload(
            customer,
            receipt(reference, amount_minor, moment.date()),
            FileObject.Purpose.TRANSFER_PROOF,
        )
        topup, _ = submit_topup(customer, proof.public_id, amount_minor, reference)
    return topup


def spendable(customer, moment):
    """The lowest balance from that moment until now.

    A demo booking can be dated before money that was released later. Spending
    today's balance there would leave a history where the wallet goes below zero.
    """
    wallet = Wallet.objects.filter(owner=customer).first()
    if wallet is None:
        return 0
    balance = lowest = wallet.available_minor
    for entry in wallet.entries.filter(created_at__gt=moment).order_by("-created_at", "-pk"):
        balance -= entry.delta_available
        lowest = min(lowest, balance)
    return lowest


def fund(customer, finance, needed_minor, moment):
    """Top the wallet up through finance until it covers an amount spent after that moment."""
    missing = needed_minor - spendable(customer, moment)
    if missing <= 0:
        return
    amount = -(-missing // TRANSFER_STEP) * TRANSFER_STEP
    topup = submit(customer, amount, moment)
    with at(moment + timedelta(hours=2)):
        review_and_approve_topup(
            finance,
            topup.public_id,
            None,
            reference=topup.submitted_reference,
            amount_minor=amount,
            transferred_on=moment.date(),
        )


def ensure_pending_topup(customer, days):
    waiting = TopUpRequest.objects.filter(
        wallet__owner=customer, state=TopUpRequest.State.SUBMITTED
    )
    if not waiting.exists():
        submit(customer, 25_000, days.moment(-1, 17))


def ensure_rejected_topup(customer, finance, days):
    if TopUpRequest.objects.filter(
        wallet__owner=customer, state=TopUpRequest.State.REJECTED
    ).exists():
        return
    topup = submit(customer, 10_000, days.moment(-6, 11))
    with at(days.moment(-6, 13)):
        reject_topup(
            finance, topup.public_id, "الصورة لا تطابق أي تحويل وصلنا. أرسل إيصال البنك نفسه."
        )


def verify_sources(customer, finance):
    for source in customer.wallet.sources.filter(available_minor__gt=0, fundingpayee__isnull=True):
        reference = source.transfer.canonical_reference
        verify_refund_destination(
            finance,
            source.pk,
            transfer_reference=reference,
            payer_reference=f"payer-{customer.username}",
            account=f"test-{customer.username}-001",
            verification_reference=f"check-{reference}",
            reason="Same payer as the original transfer.",
            expected_version=0,
        )


def ask_refund(customer, finance, amount_minor, moment):
    fund(customer, finance, amount_minor, moment - timedelta(days=1))
    number = RefundRequest.objects.filter(wallet__owner=customer).count() + 1
    with at(moment):
        verify_sources(customer, finance)
        preview = preview_refund(customer, amount_minor)
        refund, _ = request_refund(customer, f"demo-refund-{number}", preview["preview_id"])
    return refund


def ensure_waiting_refund(customer, finance, days):
    if not RefundRequest.objects.filter(wallet__owner=customer, closed_at=None).exists():
        ask_refund(customer, finance, 15_000, days.moment(-1, 12))


def ensure_complete_refund(customer, finance, days):
    refunds = RefundRequest.objects.filter(wallet__owner=customer)
    if refunds.filter(state=RefundRequest.State.COMPLETE).exists():
        return
    refund = ask_refund(customer, finance, 20_000, days.moment(-4, 10))
    with at(days.moment(-3, 11)):
        for part in refund.parts.all():
            start_refund_part(finance, f"demo-start-{part.pk}", part.pk)
            report_refund_part(finance, f"demo-report-{part.pk}", part.pk, "sent")
            part.refresh_from_db()
            match_refund_part(
                finance,
                f"demo-match-{part.pk}",
                part.pk,
                send_reference=part.attempt.send_reference,
                amount_minor=part.amount_minor,
                currency="USD",
                destination_id=part.attempt.destination_id,
                outcome="complete",
                verification_reference=f"sent-{part.pk}",
                reason="Found in the demo channel statement.",
            )
