import logging

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from rest_framework.exceptions import APIException

from apps.rentals.demo import demo_account
from apps.rentals.demo_catalog import read_demo, refresh_images


class Command(BaseCommand):
    help = (
        "Upload the demo equipment pictures again through the normal photo checks. "
        "A picture you replaced at the same position is replaced too; running it twice is safe."
    )
    requires_system_checks = []

    def handle(self, *args, **options):
        if not settings.DEMO_MODE:
            raise CommandError("DEMO_MODE is off. This command is for a local demo only.")
        if not getattr(settings, "CELERY_TASK_ALWAYS_EAGER", False):
            raise CommandError(
                "Uploads must finish inside this command. Run it with CELERY_ALWAYS_EAGER=True."
            )
        editor = demo_account("catalog")
        if editor is None:
            raise CommandError("There is no demo catalog yet. Run seed_demo first.")
        logging.getLogger("celery.app.trace").setLevel(logging.WARNING)
        try:
            changed = refresh_images(editor, read_demo("catalog.json"))
        except APIException as error:
            raise CommandError(f"The pictures could not be refreshed: {error.detail}") from error
        self.stdout.write(f"Demo pictures refreshed: {changed} changed.")
