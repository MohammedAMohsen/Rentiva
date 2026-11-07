"""Basic PostgreSQL readiness, independent of cache, broker and providers."""

import logging
from time import monotonic

from django.apps import apps
from django.conf import settings
from django.db import connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.http import JsonResponse
from django.views.decorators.http import require_GET

logger = logging.getLogger(__name__)


def _check_database():
    deadline = monotonic() + settings.READY_TIMEOUT_SECONDS

    def bounded(execute, sql, params, many, context):
        remaining = int((deadline - monotonic()) * 1000)
        if remaining <= 0:
            raise TimeoutError("Readiness deadline exceeded")
        execute(
            "SELECT set_config('statement_timeout', %s, true)", [str(remaining)], False, context
        )
        return execute(sql, params, many, context)

    with transaction.atomic(), connection.execute_wrapper(bounded):
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_setting('transaction_read_only'), pg_is_in_recovery()")
            read_only, recovery = cursor.fetchone()
            if read_only != "off" or recovery:
                raise RuntimeError("Database is not in writable mode")

            loader = MigrationLoader(connection)
            loader.check_consistent_history(connection)
            expected = set(loader.graph.nodes)
            applied = set(loader.applied_migrations)
            if expected - applied or any(
                app in loader.migrated_apps for app, name in applied - expected
            ):
                raise RuntimeError("Release migration state is incompatible")

            tables = {
                model._meta.db_table
                for model in apps.get_models(include_auto_created=True)
                if model._meta.managed and not model._meta.proxy
            }
            if not tables <= set(connection.introspection.table_names(cursor)):
                raise RuntimeError("Required application tables are missing")
            cursor.execute(
                "SELECT bool_and(has_table_privilege(current_user, t, p)) "
                "FROM unnest(%s::text[]) t CROSS JOIN "
                "unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE']) p",
                [sorted(tables)],
            )
            if cursor.fetchone()[0] is not True:
                raise RuntimeError("Required database privileges are missing")
    if monotonic() > deadline:
        raise TimeoutError("Readiness deadline exceeded")


@require_GET
def ready(request):
    # A DRF cache-backed throttle here would make Redis an implicit dependency.
    # Nginx rate limits this endpoint separately in the stage 07 deployment.
    try:
        if not apps.ready:
            raise RuntimeError("Application initialization is incomplete")
        _check_database()
    except Exception:
        logger.error("Basic readiness failed", exc_info=True)
        return JsonResponse({"status": "not_ready"}, status=503)
    return JsonResponse({"status": "ready"})
