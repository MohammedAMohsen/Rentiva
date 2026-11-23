import csv
from datetime import datetime, time, timedelta
from io import StringIO
from zoneinfo import ZoneInfo

from django.db import transaction
from django.db.models import Count, F, Sum
from django.db.models.functions import TruncDate
from django.http import HttpResponse
from django.utils import timezone
from django.utils.translation import gettext_lazy as _
from rest_framework.exceptions import APIException

from apps.rentals.models import Booking
from apps.wallet.models import LedgerEntry

from .access import lock_access
from .models import AuditEvent
from .operating import current_operating_version


class ReportConfigurationUnavailable(APIException):
    status_code = 503
    default_code = "report_configuration_unavailable"
    default_detail = _("Reporting needs a published headquarters time zone.")


def report_rows(values):
    version = current_operating_version()
    zone_name = version.configuration.get("calendar", {}).get("timezone") if version else None
    if not zone_name:
        raise ReportConfigurationUnavailable()
    zone = ZoneInfo(zone_name)
    start = datetime.combine(values["start_date"], time.min, tzinfo=zone)
    end = datetime.combine(values["end_date"] + timedelta(days=1), time.min, tzinfo=zone)
    if values["kind"] == "operations":
        # reports.view grants company aggregates, without individual agreements.
        query = Booking.objects.filter(created_at__gte=start, created_at__lt=end)
        rows = (
            query.annotate(date=TruncDate("created_at", tzinfo=zone))
            .values("date", "state")
            .annotate(count=Count("pk"))
            .order_by("date", "state")
        )
        result = [
            dict(
                row,
                metric="bookings_created",
                currency=None,
                currency_exponent=None,
                amount_minor=None,
                held_minor=None,
            )
            for row in rows
        ]
    else:
        # Group by wallet currency/exponent before summing; these are ledger
        # movements, not revenue or a snapshot of current wallet liabilities.
        query = LedgerEntry.objects.filter(created_at__gte=start, created_at__lt=end)
        result = list(
            query.annotate(
                date=TruncDate("created_at", tzinfo=zone),
                state=F("kind"),
                currency=F("wallet__currency"),
                currency_exponent=F("wallet__exponent"),
            )
            .values("date", "state", "currency", "currency_exponent")
            .annotate(
                count=Count("pk"),
                amount_minor=Sum("delta_available"),
                held_minor=Sum("delta_held"),
            )
            .order_by("date", "currency", "currency_exponent", "state")
        )
        for row in result:
            row["metric"] = "ledger_movement"
    return result, zone_name


@transaction.atomic
def export_finance(actor, values):
    lock_access(actor, "reports.view")
    lock_access(actor, "finance.export")
    values = {**values, "kind": "finance"}
    rows, zone = report_rows(values)
    stream = StringIO(newline="")
    writer = csv.writer(stream)
    fields = [
        "date",
        "metric",
        "state",
        "count",
        "currency",
        "currency_exponent",
        "amount_minor",
        "held_minor",
    ]
    writer.writerow(["timezone", *fields])
    for row in rows:
        writer.writerow([zone, *[row[field] for field in fields]])
    AuditEvent.objects.create(
        actor=actor,
        action="reports.finance_exported",
        object_ref="finance",
        changes={
            "start_date": str(values["start_date"]),
            "end_date": str(values["end_date"]),
            "timezone": zone,
            "row_count": len(rows),
        },
    )
    response = HttpResponse(stream.getvalue(), content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="rentiva-finance.csv"'
    response["Cache-Control"] = "private, no-store"
    response["X-Content-Type-Options"] = "nosniff"
    response["X-Report-Timezone"] = zone
    response["X-Report-Generated-At"] = timezone.now().isoformat()
    return response
