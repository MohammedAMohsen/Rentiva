from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.accounts.models import User
from apps.accounts.staff_services import bootstrap_manager


class Command(BaseCommand):
    help = "Grant initial administrative access to one existing active account."

    def add_arguments(self, parser):
        parser.add_argument("--email", required=True)

    def handle(self, *args, **options):
        try:
            access = bootstrap_manager(options["email"])
        except (User.DoesNotExist, APIException) as error:
            raise CommandError(
                "Initial manager could not be granted; check account/state."
            ) from error
        self.stdout.write(f"Initial manager granted to account {access.user_id}; audit recorded.")
