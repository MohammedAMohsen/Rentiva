from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.accounts.models import User
from apps.accounts.operating import current_operating_version, publish_operating_version

DEMO_CALENDAR = {
    "timezone": "Asia/Gaza",
    "workdays": [6, 0, 1, 2, 3],
    "holidays": ["2026-11-18"],
    "opens": "09:00",
    "closes": "18:00",
    "pickup_start": "09:00",
    "pickup_end": "12:00",
    "return_due": "16:00",
    "minimum_days": 1,
    "maximum_days": 14,
    "horizon_days": 60,
    "allocation_attempts": 10000,
    "allocation_ms": 250,
}
DEMO_CURRENCY = {"code": "USD", "exponent": 2}


class Command(BaseCommand):
    help = "Publish the approved preview calendar in an isolated Rentiva database."

    def add_arguments(self, parser):
        parser.add_argument("email", help="Active account with settings.manage")
        parser.add_argument("--isolated", action="store_true", required=True)

    def handle(self, *args, **options):
        if not settings.DEMO_MODE:
            raise CommandError("This replaces the calendar and closes operations: demo mode only.")
        try:
            actor = User.objects.get(email=options["email"].lower())
            previous = current_operating_version()
            configuration = dict(previous.configuration) if previous else {}
            configuration.update(calendar=DEMO_CALENDAR, currency=DEMO_CURRENCY)
            version = publish_operating_version(actor, configuration)
        except User.DoesNotExist:
            raise CommandError("The settings account does not exist.") from None
        except APIException as error:
            raise CommandError(str(error.detail)) from error
        self.stdout.write(f"Published isolated calendar version {version.pk}.")
