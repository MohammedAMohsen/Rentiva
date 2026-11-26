"""Keep the isolated connected-journey fixture alive for manual Postman requests."""

import argparse
import gc
import json
import os
import secrets
import shutil
import subprocess
import sys
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

from verify_slice01 import BACKEND, run, wait_until
from verify_slice03 import seed_scenario
from verify_slice07 import stage_pickup_window
from verify_slice11 import scanner
from verify_slice14_lifecycle import require_disposable


def write_private(path, value):
    with path.open("w") as stream:
        os.chmod(path, 0o600)
        json.dump(value, stream, indent=2)
        stream.write("\n")


def manual_session(port, web_port, manager, check, report, functional_only):
    from django.conf import settings
    from django.db import connection
    from django.utils import timezone
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode
    from redis import Redis, RedisError
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import OperatingVersion, StaffAccess, User
    from apps.accounts.tokens import activation_token
    from apps.catalog.models import EquipmentModel
    from apps.catalog.services import publish_price
    from apps.rentals.booking_fixtures import set_booking_gate
    from apps.rentals.calendar import RentalCalendar
    from apps.rentals.models import Allocation, Booking, Unit
    from apps.rentals.services import update_unit
    from apps.wallet.models import LedgerEntry, SettlementCase
    from apps.wallet.tasks import scan_settlement_deadlines
    from apps.wallet.test_fixtures import receipt

    require_disposable()
    _, other, first, second = seed_scenario(manager)
    root = Path(os.environ["SLICE14_MANUAL_ROOT"])
    environment = json.loads(
        (BACKEND.parent / "postman/Rentiva-local.postman_environment.json").read_text()
    )
    calendar = RentalCalendar.from_configuration(
        OperatingVersion.objects.order_by("-pk").first().configuration
    )
    amend_day = calendar.next_workday(second)
    model = EquipmentModel.objects.get(slug="alpha-7")
    units = list(Unit.objects.filter(model=model).order_by("pk"))
    values = {
        "base_url": f"http://127.0.0.1:{port}",
        "journey_account_day": str(first),
        "journey_guest_day": str(second),
        "journey_amend_day": str(amend_day),
        "journey_extend_day": str(calendar.next_workday(amend_day)),
        "journey_transfer_day": str(timezone.localdate(timezone=ZoneInfo("Asia/Gaza"))),
        "journey_email": "journey14@example.test",
        "journey_password": secrets.token_urlsafe(30),
        "journey_confirmation_key": "journey14-confirmation",
        "journey_unit_a": str(units[0].pk),
        "journey_unit_b": str(units[1].pk),
        "synthetic_receipt_path": str(root / "synthetic.png"),
    }
    actors = {"other_customer_token": other}
    for name, number, grant in (
        ("operations", 9, "operations"),
        ("finance", 11, "finance"),
        ("support", 13, "support"),
        ("journey_dispatcher", 15, "support.assign"),
    ):
        actor = User.objects.get(username=f"fixture{number}")
        StaffAccess.objects.filter(user=actor).update(grants=[grant])
        actors[name + "_token"] = actor
    values["journey_agent_id"] = str(actors["support_token"].pk)

    def tokens():
        result = {key: str(AccessToken.for_user(actor)) for key, actor in actors.items()}
        owner = User.objects.filter(email=values["journey_email"], is_active=True).first()
        if owner:
            result["journey_token"] = str(AccessToken.for_user(owner))
        write_private(root / "tokens.json", result)
        return result

    values.update(tokens())
    for entry in environment["values"]:
        if entry["key"] in values:
            entry["value"] = values[entry["key"]]
    environment["name"] = "Rentiva disposable14 manual"
    write_private(root / "manual.postman_environment.json", environment)
    (root / "synthetic.png").write_bytes(receipt("Synthetic journey evidence").read())
    os.chmod(root / "synthetic.png", 0o600)
    report.update(manual_only=True, benchmarks_skipped=True, commands=[],
                  database=connection.settings_dict["NAME"])
    recovered = None
    stream = None

    def owner_booking():
        return Booking.objects.select_related("current_revision").get(
            customer__email=values["journey_email"]
        )

    print(json.dumps({"manual_ready": True, "directory": str(root),
                      "environment": str(root / "manual.postman_environment.json"),
                      "commands": (
                          "activate tokens open close price block unblock pickup "
                          "deadline redis-stop redis-start scan status finish"
                      )}), flush=True)
    try:
        for line in sys.stdin:
            command = line.strip()
            if not command:
                continue
            require_disposable()
            try:
                if command == "finish":
                    break
                if command == "activate":
                    owner = User.objects.get(email=values["journey_email"], is_active=False)
                    write_private(root / "activation.json", {
                        "journey_uid": urlsafe_base64_encode(force_bytes(owner.pk)),
                        "journey_activation_token": activation_token.make_token(owner),
                        "journey_inactive_token": str(AccessToken.for_user(owner)),
                    })
                elif command == "tokens":
                    tokens()
                elif command in ("open", "close"):
                    set_booking_gate(manager, command == "open")
                elif command == "price":
                    if model.prices.order_by("-version").first().daily_minor != 100:
                        raise ValueError("Price already changed; start fresh to restart.")
                    publish_price(manager, model.pk, 150, 500)
                elif command in ("block", "unblock"):
                    state = "maintenance" if command == "block" else "ready"
                    update_unit(actors["operations_token"], units[1].pk, {"physical_state": state})
                elif command == "pickup":
                    booking = owner_booking()
                    if booking.current_revision.sequence != 2 or Allocation.objects.filter(
                        demand__booking=booking
                    ).exists():
                        raise ValueError("Retiming requires unprepared revision2.")
                    stage_pickup_window(booking.current_revision)
                elif command == "deadline":
                    case = SettlementCase.objects.select_related("current_revision").get(
                        booking=owner_booking())
                    current = case.current_revision
                    if current.sequence != 2 or current.disputes.count() != 1:
                        raise ValueError("Retiming requires S2 after D2.")
                    deadline = timezone.now() - timedelta(seconds=1)
                    type(current).objects.filter(pk=current.pk).update(
                        published_at=deadline - timedelta(days=10),
                        deadline_exclusive_at=deadline,
                        deadline_local_date=deadline.astimezone(ZoneInfo(current.timezone)).date(),
                    )
                    before = LedgerEntry.objects.count()
                    for _ in range(2):
                        task = scan_settlement_deadlines.delay()
                        task.get(timeout=20)
                        task.forget()
                        del task
                    current.refresh_from_db()
                    check("manual deadline flags review only", current.review_due, True)
                    check("manual deadline preserves money", LedgerEntry.objects.count(), before)
                elif command == "redis-stop":
                    parsed = urlparse(settings.REDIS_URL)
                    if parsed.hostname != "127.0.0.1" or not parsed.port:
                        raise ValueError("Only this session's loopback Redis is supported.")
                    Redis.from_url(settings.REDIS_URL).shutdown(nosave=True)
                elif command == "redis-start":
                    if recovered is not None:
                        raise ValueError("One recovery per session; start fresh to repeat.")
                    parsed = urlparse(settings.REDIS_URL)
                    try:
                        if Redis.from_url(settings.REDIS_URL).ping():
                            raise ValueError("Stop the session's Redis before recovery.")
                    except RedisError:
                        pass
                    stream = (root / "recovered-redis.txt").open("w")
                    recovered = subprocess.Popen([
                        shutil.which("redis-server"), "--bind", "127.0.0.1", "--port",
                        str(parsed.port), "--save", "", "--appendonly", "no", "--dir", str(root),
                    ], stdout=stream, stderr=subprocess.STDOUT)

                    def healthy():
                        try:
                            return Redis.from_url(settings.REDIS_URL).ping()
                        except RedisError:
                            return False

                    wait_until(healthy)
                elif command == "scan":
                    scanner(report)
                elif command == "status":
                    print(json.dumps({"bookings": Booking.objects.count(),
                                      "ledger_entries": LedgerEntry.objects.count()}), flush=True)
                else:
                    raise ValueError("Unknown command; use the documented command list.")
            except (
                ValueError, User.DoesNotExist, Booking.DoesNotExist, SettlementCase.DoesNotExist
            ):
                print(json.dumps({"command": command, "result": "refused",
                                  "hint": "Check the guide's stage/preconditions."}), flush=True)
                continue
            report["commands"].append(command)
            print(json.dumps({"command": command, "result": "done"}), flush=True)
    finally:
        # Release result consumers while this session's broker is still reachable.
        gc.collect()
        if recovered is not None and recovered.poll() is None:
            recovered.terminate()
            recovered.wait(timeout=10)
        if stream:
            stream.close()
    report["manual_session_ended"] = True
    report["acceptance"] = "Session ended; this is not an automated journey or independent verdict."


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True,
                        help="Fresh sanitized session report; never an acceptance verdict.")
    options = parser.parse_args()
    if options.output.exists():
        raise SystemExit("Use a fresh output report.")
    os.umask(0o077)
    with TemporaryDirectory(prefix="rentiva14-manual-") as directory:
        os.environ.update(
            SLICE14_MANUAL_ROOT=directory, ISOLATED_TOPUPS="true", ISOLATED_ASSISTANT="false",
            ISOLATED_NOTIFICATIONS="true", NOTIFICATION_FAKE_ROOT=directory,
            ISOLATED_INSPECTION_PHOTOS="true", ISOLATED_SUPPORT="true", ISOLATED_REFUNDS="true",
        )
        run(options.output.resolve(), functional_only=True,
            catalog_scenario=manual_session, scenario_name="slice14_manual")
