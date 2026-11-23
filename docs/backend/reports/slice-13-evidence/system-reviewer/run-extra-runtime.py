"""Independent HTTP/authorization/aggregation checks, using disposable services."""
import argparse
import os
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT/"backend/scripts"))
from verify_slice01 import Client, run
from verify_slice13 import scenario as standard_scenario

def scenario(proxy_port, web_port, manager, check, report, functional_only):
    standard_scenario(proxy_port, web_port, manager, check, report, functional_only)
    from datetime import date
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event
    from time import monotonic, sleep
    from zoneinfo import ZoneInfo
    from django.db import close_old_connections, connection, transaction
    from django.utils import timezone
    from rest_framework.exceptions import PermissionDenied
    from rest_framework_simplejwt.tokens import AccessToken
    from apps.accounts.models import AuditEvent, Profile, StaffAccess, User
    from apps.accounts.reports import export_finance
    from apps.wallet.models import LedgerEntry, Wallet

    owner=User.objects.get(username="fixture5")
    other=User.objects.get(username="fixture7")
    reader=User.objects.get(username="fixture13")
    base=f"http://127.0.0.1:{web_port}"
    client=Client(base,str(AccessToken.for_user(owner)))
    user_before=owner.is_staff
    User.objects.filter(pk=owner.pk).update(is_staff=True)
    day=timezone.now().astimezone(ZoneInfo("Asia/Gaza")).date()
    query=f"start_date={day}&end_date={day}"
    for path in ("/api/v1/staff/reports/?"+query,"/api/v1/staff/reports/export/?"+query):
        check("is_staff alone grants no report/export", client.request("GET",path)[0],403)
    check("is_staff alone yields no domain grants",client.request("GET","/api/v1/staff/me/")[1]["grants"],[])
    User.objects.filter(pk=owner.pk).update(is_staff=user_before)

    for locale,header in (("ar","en"),("en","ar"),("ar","en")):
        Profile.objects.filter(user=owner).update(preferred_language=locale)
        code,body,headers=client.request("PATCH","/api/v1/profile/me/",{"phone":"x"*1000},headers={"Accept-Language":header})
        check("HTTP parameterized field error400 "+locale,code,400)
        check("HTTP JWT language precedes visitor "+locale,headers["Content-Language"],locale)
        check("HTTP error language content "+locale,any("\u0600"<=c<="\u06ff" for c in str(body)),locale=="ar")
    guest=Client(base)
    check("guest language does not inherit prior JWT",guest.request("GET","/api/v1/content/missing/",headers={"Accept-Language":"en"})[2]["Content-Language"],"en")
    check("guest fallback remains Arabic",guest.request("GET","/api/v1/content/missing/")[2]["Content-Language"],"ar")
    code,body,headers=Client(base,"invalid").request("GET","/api/v1/catalog/snapshot/")
    check("snapshot ignores invalid bearer",code,200)
    check("snapshot omits private language","Content-Language" in headers,False)
    check("snapshot public exact fields",sorted(body["results"][0]),sorted(["id","slug","names","description","guide"]))
    check("snapshot explicit stale metadata",(body["offline_only"],body["requires_online_recheck"]),(True,True))

    wallet=Wallet.objects.create(owner=other,currency="EUR",exponent=0)
    LedgerEntry.objects.create(wallet=wallet,actor=other,kind=LedgerEntry.Kind.TOPUP,operation_ref=__import__("uuid").uuid4(),delta_available=7,delta_held=0)
    reader_client=Client(base,str(AccessToken.for_user(reader)))
    code,body,headers=reader_client.request("GET","/api/v1/staff/reports/?"+query+"&kind=finance")
    rows=body["results"]
    check("mixed currency report200",code,200)
    euro=[r for r in rows if r["currency"]=="EUR"]
    check("mixed currency remains separate",len(euro),1)
    check("mixed currency amount retains exponent",(euro[0]["currency_exponent"],euro[0]["amount_minor"]),(0,"7"))
    check("USD rows remain independent",any(r["currency"]=="USD" for r in rows),True)
    for suffix in ("&kind=invalid",):
        check("invalid report kind400",reader_client.request("GET","/api/v1/staff/reports/?"+query+suffix)[0],400)
    check("terminal calendar year rejected400",reader_client.request("GET","/api/v1/staff/reports/?start_date=9999-12-31&end_date=9999-12-31")[0],400)

    from apps.rentals.booking_fixtures import next_rental_day
    from apps.rentals.quotes import create_phone_quote
    applicant=User.objects.get(username="fixture17")
    operator=User.objects.get(username="fixture9")
    Profile.objects.filter(user=applicant).update(preferred_language="ar",phone="+970599000000")
    rental_day=next_rental_day(40)
    quote=create_phone_quote(operator,applicant.pk,rental_day,rental_day,[{"model":"bench-299","quantity":1}],{"kind":"personal"})
    entries_before=LedgerEntry.objects.count()
    applicant_client=Client(base,str(AccessToken.for_user(applicant)))
    code,body,headers=applicant_client.request("POST","/api/v1/bookings/",{"quote_id":str(quote.public_id),"revision":quote.revision},headers={"Idempotency-Key":"review13-insufficient-funds","Accept-Language":"en"})
    check("insufficient funds remains409",code,409)
    check("insufficient funds code stays stable",body["code"],"insufficient_funds")
    check("insufficient funds prefers account Arabic",headers["Content-Language"],"ar")
    check("insufficient funds detail translated",any("\u0600"<=c<="\u06ff" for c in body["detail"]),True)
    check("insufficient funds creates no ledger effect",LedgerEntry.objects.count(),entries_before)

    reached=Event()
    worker_pid=[]
    count=AuditEvent.objects.filter(action="reports.finance_exported").count()
    def export_after_revoke():
        close_old_connections()
        def observe(execute,sql,params,many,context):
            if "SELECT id FROM accounts_staffaccess" in sql:
                reached.set()
            return execute(sql,params,many,context)
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                worker_pid.append(cursor.fetchone()[0])
            try:
                with connection.execute_wrapper(observe):
                    export_finance(reader,{"start_date":day,"end_date":day,"kind":"finance"})
                return "unexpected_export"
            except PermissionDenied:
                return "denied"
        finally:
            connection.close()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            access=StaffAccess.objects.select_for_update().get(user=reader)
            future=pool.submit(export_after_revoke)
            if not reached.wait(10):
                raise AssertionError("Exporter never reached authorization lock")
            deadline=monotonic()+5
            blocked=False
            while monotonic()<deadline:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT cardinality(pg_blocking_pids(%s))",[worker_pid[0]])
                    blocked=bool(cursor.fetchone()[0])
                if blocked:break
                sleep(.01)
            check("export waits on current grant PostgreSQL lock",blocked,True)
            access.grants=["reports.view"]
            access.save(update_fields=["grants"])
        check("export rereads revoked grant after wait",future.result(timeout=10),"denied")
    check("revoked export creates no success audit",AuditEvent.objects.filter(action="reports.finance_exported").count(),count)
    check("HTTP revoked export403",reader_client.request("GET","/api/v1/staff/reports/export/?"+query)[0],403)
    report["independent_additions"]="HTTP state/language/cache/admin-grant checks, EUR/USD aggregate separation, two-connection export-revocation race"

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--functional-only",action="store_true")
    args=parser.parse_args()
    os.environ.update(ISOLATED_NOTIFICATIONS="true",ISOLATED_TOPUPS="true")
    run(args.output.resolve(),functional_only=args.functional_only,catalog_scenario=scenario,scenario_name="slice13system")
