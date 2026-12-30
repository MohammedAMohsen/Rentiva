import json

from django.core.management.base import BaseCommand, CommandError

from apps.wallet.balance_check import check_wallets


class Command(BaseCommand):
    help = "Compare every wallet with its movements and report differences without fixing them."

    def handle(self, *args, **options):
        result = check_wallets()
        self.stdout.write(json.dumps(result))
        if result["different"]:
            raise CommandError("Some wallets differ from their movements. See the log lines above.")
