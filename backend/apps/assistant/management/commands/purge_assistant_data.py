from django.core.management.base import BaseCommand

from apps.assistant.retention import expire_and_purge


class Command(BaseCommand):
    help = "Purge expired local assistant data; also run before restored data is exposed."

    def handle(self, *args, **options):
        result = expire_and_purge()
        self.stdout.write(" ".join(f"{key}={value}" for key, value in result.items()))
