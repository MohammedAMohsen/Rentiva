import psycopg
from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from psycopg import sql

from apps.accounts.models import User
from apps.rentals.demo import (
    LOGINS_FILE,
    demo_email,
    ensure_demo_accounts,
    open_demo_operations,
    save_logins,
)


def create_database_if_missing():
    database = settings.DATABASES["default"]
    with psycopg.connect(
        dbname="postgres",
        user=database["USER"],
        password=database["PASSWORD"],
        host=database["HOST"],
        port=database["PORT"],
        connect_timeout=3,
        autocommit=True,
    ) as connection:
        name = database["NAME"]
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s", [name]
        ).fetchone()
        if not exists:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        return not exists


class Command(BaseCommand):
    help = "Make the local demo usable: database, migrations, open operations, three accounts."
    # The database may not exist yet, so the usual checks cannot run first.
    requires_system_checks = []

    def handle(self, *args, **options):
        if not settings.DEMO_MODE:
            raise CommandError(
                "DEMO_MODE is off. Set DEMO_MODE=True in backend/.env to prepare a local demo."
            )
        try:
            created = create_database_if_missing()
        except psycopg.OperationalError as error:
            raise CommandError(
                "Cannot reach PostgreSQL. Check that it runs and that DB_USER, DB_PASSWORD, "
                f"DB_HOST and DB_PORT in backend/.env are right.\n{error}"
            ) from error
        if created:
            self.stdout.write(f"Created database {settings.DATABASES['default']['NAME']}.")
        call_command("migrate", interactive=False, verbosity=0)
        with transaction.atomic():
            passwords = ensure_demo_accounts()
            open_demo_operations(User.objects.get(email=demo_email("owner")))
            if passwords:
                # Inside the transaction: no account may exist without a saved password.
                save_logins(passwords)
        self.stdout.write(f"Demo ready. Logins: {LOGINS_FILE}")
