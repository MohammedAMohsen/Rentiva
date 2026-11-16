import json
import time

from django.core.management.base import BaseCommand
from django.db import close_old_connections

from apps.notifications.dispatch import scan_deliveries


class Command(BaseCommand):
    help = "Recover due notification work from PostgreSQL independently of Redis/Beat."

    def add_arguments(self, parser):
        parser.add_argument("--loop", action="store_true", help="Scan every approved 60 seconds.")

    def handle(self, *args, **options):
        while True:
            close_old_connections()
            self.stdout.write(json.dumps(scan_deliveries()))
            if not options["loop"]:
                return
            time.sleep(60)
