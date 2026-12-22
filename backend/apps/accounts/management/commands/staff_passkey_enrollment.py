from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import PermissionDenied

from apps.accounts.models import User
from apps.accounts.staff_passkeys import issue_enrollment


class Command(BaseCommand):
    help = "Issue a staff passkey enrollment code after verifying the employee's identity."

    def add_arguments(self, parser):
        parser.add_argument(
            "--operator", required=True, help="Email of the responsible team manager."
        )
        parser.add_argument("--staff", required=True, help="Email of the verified employee.")
        parser.add_argument(
            "--recovery", action="store_true", help="Revoke existing keys and portal sessions."
        )

    def handle(self, *args, **options):
        try:
            operator = User.objects.get(email__iexact=options["operator"])
            staff = User.objects.get(email__iexact=options["staff"])
            return issue_enrollment(operator, staff, recovery=options["recovery"])
        except User.DoesNotExist:
            raise CommandError("Select existing operator and staff accounts.") from None
        except PermissionDenied as error:
            raise CommandError(str(error.detail)) from None
