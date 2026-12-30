import logging

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.rentals.demo import LOGINS_FILE, demo_account
from apps.rentals.demo_catalog import read_demo, seed_catalog, seed_pages
from apps.rentals.demo_people import seed_people
from apps.rentals.demo_story import tell_story


class Command(BaseCommand):
    help = "Fill the local demo: equipment, packages, pages, people and rentals in every state."
    requires_system_checks = []

    def handle(self, *args, **options):
        if not settings.DEMO_MODE:
            raise CommandError(
                "DEMO_MODE is off. Set DEMO_MODE=True in backend/.env to fill a local demo."
            )
        if settings.DEMO_SMTP:
            raise CommandError("Demo people have no mailbox. Run seed_demo with DEMO_SMTP=False.")
        if not getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
            raise CommandError(
                "Uploads must finish inside this command. Run it with CELERY_ALWAYS_EAGER=True."
            )
        # One line for each of 150 small tasks would hide the result.
        logging.getLogger("celery.app.trace").setLevel(logging.WARNING)
        call_command("prepare_demo", stdout=self.stdout)
        self.stdout.write("Filling the demo. The first time takes about a minute...")
        self.stdout.flush()
        data = read_demo("catalog.json")
        try:
            seed_pages(demo_account("owner"))
            seed_people()
            seed_catalog(demo_account("catalog"), demo_account("operations"), data)
        except APIException as error:
            raise CommandError(f"The demo could not be filled: {error.detail}") from error
        problems = tell_story(data)
        for name, reason in problems:
            self.stderr.write(f"Skipped {name}: {reason}")
        if problems:
            raise CommandError(f"{len(problems)} demo scenarios are missing. The rest is ready.")
        self.stdout.write(f"Demo data ready. Logins: {LOGINS_FILE}")
