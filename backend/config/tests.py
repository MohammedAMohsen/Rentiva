from unittest.mock import patch

from django.core.cache import cache
from django.db import OperationalError, connection
from django.db.migrations.recorder import MigrationRecorder
from django.test import TestCase, TransactionTestCase
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient


class BasicReadinessTests(TestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    def test_ready_is_public_unversioned_and_checks_real_postgresql(self):
        response = self.client.get("/api/ready/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ready"})

    def test_ready_does_not_use_cache_or_broker(self):
        with (
            patch("django.core.cache.cache.get", side_effect=ConnectionError) as get,
            patch("django.core.cache.cache.set", side_effect=ConnectionError) as set_,
            patch("celery.app.task.Task.delay", side_effect=ConnectionError) as task,
        ):
            self.assertEqual(self.client.get("/api/ready/").status_code, 200)
        get.assert_not_called()
        set_.assert_not_called()
        task.assert_not_called()

    def test_dependency_health_remains_degraded_for_a_failed_cache_probe(self):
        with patch("config.health._cache", side_effect=ConnectionError):
            response = self.client.get("/api/health/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["cache"], "error")

    def test_database_failure_is_reported_without_diagnostics_in_the_body(self):
        with patch("config.readiness.connection.cursor", side_effect=OperationalError("private")):
            response = self.client.get("/api/ready/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json(), {"status": "not_ready"})

    def test_missing_release_migration_is_not_ready(self):
        MigrationRecorder.Migration.objects.filter(
            app="accounts", name="0007_remove_profile_avatar_remove_profile_bio_and_more"
        ).delete()
        self.assertEqual(self.client.get("/api/ready/").status_code, 503)

    def test_database_ahead_of_this_account_release_is_not_ready(self):
        MigrationRecorder.Migration.objects.create(app="accounts", name="9999_future")
        self.assertEqual(self.client.get("/api/ready/").status_code, 503)

    def test_missing_database_write_privileges_are_not_ready(self):
        def refuse(execute, sql, params, many, context):
            if sql.startswith("SELECT bool_and(has_table_privilege"):
                return execute("SELECT false", None, many, context)
            return execute(sql, params, many, context)

        with connection.execute_wrapper(refuse):
            self.assertEqual(self.client.get("/api/ready/").status_code, 503)

    def test_ready_does_not_write_application_or_migration_data(self):
        with CaptureQueriesContext(connection) as queries:
            self.assertEqual(self.client.get("/api/ready/").status_code, 200)
        self.assertTrue(queries)
        for query in queries:
            self.assertNotIn(
                query["sql"].split()[0].upper(), {"INSERT", "UPDATE", "DELETE", "CREATE"}
            )

    def test_timeout_is_a_generic_failure(self):
        with patch("config.readiness.monotonic", side_effect=[0, 3]):
            self.assertEqual(self.client.get("/api/ready/").status_code, 503)


class ReadOnlyDatabaseReadinessTests(TransactionTestCase):
    def test_read_only_database_session_is_not_ready(self):
        with connection.cursor() as cursor:
            cursor.execute("SET default_transaction_read_only = on")
        try:
            self.assertEqual(APIClient().get("/api/ready/").status_code, 503)
        finally:
            with connection.cursor() as cursor:
                cursor.execute("SET default_transaction_read_only = off")
