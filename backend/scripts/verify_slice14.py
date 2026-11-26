"""Verify the connected slice14-A journey in a disposable local stack.

This checkpoint ends at booking confirmation. It is not final slice14 acceptance.
"""

import argparse
import http.cookiejar
import json
import os
import secrets
from pathlib import Path
from tempfile import TemporaryDirectory
from zoneinfo import ZoneInfo

from verify_slice01 import BACKEND, run, wait_until
from verify_slice02 import matches_example, resolve
from verify_slice03 import seed_scenario
from verify_slice04 import curl


def verify_postman(port, manager, other, first, second, check, report, *, outage=False):
    from django.db.models import Sum
    from django.utils import timezone
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import Profile, StaffAccess, User
    from apps.accounts.tokens import activation_token
    from apps.files.models import FileObject
    from apps.notifications.models import Delivery, Notification
    from apps.rentals.booking_fixtures import set_booking_gate
    from apps.rentals.models import (
        Allocation,
        Booking,
        CapacityDemand,
        Cart,
        MergeIntent,
        RentalSlot,
    )
    from apps.wallet.ledger import reconcile_wallet
    from apps.wallet.models import FundAllocation, FundingSource, LedgerEntry, TopUpRequest, Wallet
    from apps.wallet.test_fixtures import receipt

    variables = {
        "base_url": f"http://127.0.0.1:{port}",
        "journey_account_day": str(first),
        "journey_guest_day": str(second),
        "journey_transfer_day": str(timezone.localdate(timezone=ZoneInfo("Asia/Gaza"))),
        "journey_email": "journey14@example.test",
        "journey_password": secrets.token_urlsafe(30),
        "journey_confirmation_key": "journey14-confirmation",
        "other_customer_token": str(AccessToken.for_user(other)),
    }
    for name, number, grant in (
        ("operations", 9, "operations"),
        ("finance", 11, "finance"),
        ("support", 13, "support"),
    ):
        actor = User.objects.get(username=f"fixture{number}")
        StaffAccess.objects.filter(user=actor).update(grants=[grant])
        variables[name + "_token"] = str(AccessToken.for_user(actor))

    collection = json.loads(
        (BACKEND.parent / "postman/Rentiva.postman_collection.json").read_text()
    )
    folder = next(item for item in collection["item"] if item["name"].startswith("Slice 14 A "))
    owner = None
    with TemporaryDirectory(prefix="rentiva14-browser-") as scratch:
        scratch = Path(scratch)
        jar = scratch / "signup.cookies"
        proof = scratch / "synthetic.png"
        proof.write_bytes(receipt("Synthetic slice14 transfer").read())
        for number, item in enumerate(folder["item"], start=1):
            if number == 10:
                jar = scratch / "merge.cookies"
            if number in (18, 24, 35, 43):
                set_booking_gate(manager, True)
            if number in (23, 33, 36):
                set_booking_gate(manager, False)
            if number == 30 and outage:
                from verify_slice14_lifecycle import stop_broker

                stop_broker(variables, check)
            if jar.exists():
                cookies = http.cookiejar.MozillaCookieJar(str(jar))
                cookies.load(ignore_discard=True, ignore_expires=True)
                for cookie in cookies:
                    if cookie.name == "csrftoken":
                        variables["journey_csrf"] = cookie.value
            status, data, headers = curl(item["request"], variables, receipt=proof, cookie_jar=jar)
            if number == 22:
                wait_until(
                    lambda item=item, jar=jar: (
                        curl(item["request"], variables, cookie_jar=jar)[1].get("state") == "ready"
                    )
                )
                status, data, headers = curl(item["request"], variables, cookie_jar=jar)
            expected = item["response"][0]
            check(item["name"], status, expected["code"])
            check(f"{number:02} no shared cache", b"no-store" in headers.lower(), True)

            if number in (1, 6, 10):
                variables["journey_csrf"] = data["csrfToken"]
            if number == 3:
                owner = User.objects.get(email=variables["journey_email"])
                check("signup remains inactive until activation", owner.is_active, False)
                check(
                    "guest cart bound while inactive", Cart.objects.filter(owner=owner).count(), 1
                )
                variables.update(
                    journey_uid=urlsafe_base64_encode(force_bytes(owner.pk)),
                    journey_activation_token=activation_token.make_token(owner),
                    journey_inactive_token=str(AccessToken.for_user(owner)),
                )
            if number in (7, 12):
                variables["journey_token"] = data["access"]
            if number == 8:
                variables["journey_account_line"] = data["lines"][0]["id"]
            if number == 13:
                merge = data["merges"][0]
                variables.update(
                    journey_merge_id=merge["id"],
                    journey_merge_revision=data["revision"],
                    journey_revision=data["revision"],
                    journey_guest_line=merge["guest"]["lines"][0]["id"],
                )
                check("account period preserved during conflict", data["start_date"], str(first))
            if number in (16, 17):
                variables["journey_revision"] = data["revision"]
                check("merge retains individual and package", len(data["lines"]), 2)
                check(
                    "merge rechecks combined model quantity",
                    data["preview"]["items"][0]["requested_model_quantity"],
                    2,
                )
                check(
                    "one resolved merge",
                    MergeIntent.objects.filter(
                        account=owner,
                        public_id=variables["journey_merge_id"],
                        resolved_at__isnull=False,
                    ).count(),
                    1,
                )
            if number == 18:
                variables.update(
                    journey_quote_id=data["quote_id"], journey_quote_revision=data["revision"]
                )
            if number in (14, 15, 18, 20, 23, 33, 34):
                check(
                    f"{number:02} no partial booking",
                    Booking.objects.filter(customer=owner).count(),
                    0,
                )
                check(
                    f"{number:02} no capacity reservation", CapacityDemand.objects.exists(), False
                )
                check(
                    f"{number:02} no financial booking movement",
                    LedgerEntry.objects.filter(
                        kind__in=[LedgerEntry.Kind.RENT, LedgerEntry.Kind.HOLD]
                    ).count(),
                    0,
                )
            if number == 21:
                variables["journey_proof_id"] = data["id"]
            if number == 22:
                check(
                    "real worker verified transfer image",
                    FileObject.objects.get(public_id=variables["journey_proof_id"]).state,
                    "ready",
                )
            if number == 23:
                check("closed submission creates no topup", TopUpRequest.objects.exists(), False)
            if number == 24:
                variables["journey_topup_id"] = data["id"]
            if number == 29:
                variables["journey_review_id"] = data["review"]["id"]
            if number == 31:
                check(
                    "one transfer credit after replay",
                    LedgerEntry.objects.filter(
                        wallet__owner=owner, kind=LedgerEntry.Kind.TOPUP
                    ).count(),
                    1,
                )
                if outage:
                    pending = Delivery.objects.get(
                        notification__event__kind="topup.approved",
                        notification__event__resource_ref=variables["journey_topup_id"],
                    )
                    check("outage leaves topup notice pending", pending.state, "pending")
                    check("outage consumes no topup delivery attempt", pending.attempts, 0)
            if number == 35:
                variables["journey_booking_id"] = data["booking_id"]
                check(
                    "confirmed package essential flag",
                    [i["essential"] for i in data["agreement"]["items"] if i["package"]],
                    [True],
                )
            if number == 36:
                check(
                    "recovery returns same committed booking",
                    data["booking_id"],
                    variables["journey_booking_id"],
                )
            if expected["body"] is not None:
                example = json.loads(resolve(expected["body"], variables))
                check(f"{number:02} documented fields", matches_example(data, example), True)

    wallet = Wallet.objects.get(owner=owner)
    check("final available balance", wallet.available_minor, 3800)
    check("final deposit hold", wallet.held_minor, 1000)
    check("one booking", Booking.objects.filter(customer=owner).count(), 1)
    check("one rental charge", wallet.entries.filter(kind=LedgerEntry.Kind.RENT).count(), 1)
    check("one deposit movement", wallet.entries.filter(kind=LedgerEntry.Kind.HOLD).count(), 1)
    check(
        "two rental quantity slots", RentalSlot.objects.filter(booking__customer=owner).count(), 2
    )
    check("no premature physical allocation", Allocation.objects.exists(), False)
    check("one verified funding source", FundingSource.objects.filter(wallet=wallet).count(), 1)
    check(
        "original source backs rent and deposit",
        FundAllocation.objects.filter(
            entry__wallet=wallet,
            entry__kind__in=[LedgerEntry.Kind.RENT, LedgerEntry.Kind.HOLD],
        ).aggregate(total=Sum("amount_minor"))["total"],
        1200,
    )
    check("booking remains avatar-free", Profile.objects.get(user=owner).avatar_file_id, None)
    notices = Notification.objects.filter(
        recipient=owner,
        event__kind="booking.confirmed",
        event__resource_ref=variables["journey_booking_id"],
    )
    check("one committed confirmation notice", notices.count(), 1)
    check(
        "one durable confirmation delivery intent",
        Delivery.objects.filter(notification__in=notices).count(),
        1,
    )
    reconcile_wallet(wallet.pk)
    check("wallet source/ledger reconciliation", True, True)
    report["postman_requests"] = len(folder["item"])
    report["checkpoint"] = (
        "14-A connected guest-to-booking journey; lifecycle and final acceptance pending"
    )
    report["activation_token_source"] = (
        "local purpose-specific fixture, not a mailbox-delivery proof"
    )
    return owner, variables


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    customer, other, first, second = seed_scenario(manager)
    lifecycle = os.environ.get("SLICE14_THROUGH") == "lifecycle"
    owner, variables = verify_postman(
        proxy_port, manager, other, first, second, check, report, outage=lifecycle
    )
    if lifecycle:
        from verify_slice14_lifecycle import complete_journey

        complete_journey(proxy_port, manager, owner, variables, check, report)
    report["benchmarks_skipped"] = True
    report["remaining_acceptance"] = [
        "measured performance and complete regression acceptance",
        "full local gate, whole-reference traceability and independent full-system review",
        "final backend documentation/OpenAPI and authorized publication/CI",
    ]
    if not lifecycle:
        report["remaining_acceptance"].insert(0, "connected lifecycle and actual Redis recovery")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--through", choices=("booking", "lifecycle"), default="booking")
    parser.add_argument(
        "--functional-only",
        action="store_true",
        required=True,
        help="Functional proof only; final slice14 measurements are pending.",
    )
    options = parser.parse_args()
    os.environ.update(
        ISOLATED_TOPUPS="true",
        ISOLATED_ASSISTANT="false",
        SLICE14_THROUGH=options.through,
        SLICE14_EVIDENCE_DIR=str(options.output.resolve().parent),
    )
    with TemporaryDirectory(prefix="rentiva14-provider-") as provider:
        if options.through == "lifecycle":
            os.environ.update(
                ISOLATED_NOTIFICATIONS="true",
                NOTIFICATION_FAKE_ROOT=provider,
                ISOLATED_INSPECTION_PHOTOS="true",
                ISOLATED_SUPPORT="true",
                ISOLATED_REFUNDS="true",
            )
        run(
            options.output.resolve(),
            functional_only=options.functional_only,
            catalog_scenario=scenario,
            scenario_name="slice14",
        )
