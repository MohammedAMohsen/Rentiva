import queue
import tempfile
import threading
import time
from datetime import timedelta
from unittest.mock import patch

from django.core.files.base import ContentFile
from django.db import close_old_connections, connection, connections, transaction
from django.test import TransactionTestCase, override_settings
from django.utils import timezone
from rest_framework.exceptions import NotFound, PermissionDenied

from apps.files.models import FileObject
from apps.files.services import (
    TooManyUnusedFiles,
    cleanup_file,
    create_upload,
    update_profile,
)

from .access import MANAGER_GRANTS, lock_access
from .google_auth import get_or_create_user_from_google
from .models import OperatingState, OperatingVersion, StaffAccess, User
from .operating import CommercialOperationsDisabled, lock_operating_state
from .staff_services import set_staff_grants


class AccessAndFileConcurrencyTests(TransactionTestCase):
    def setUp(self):
        self.manager = User.objects.create_user(username="manager", email="m@example.test")
        self.employee = User.objects.create_user(username="employee", email="e@example.test")
        StaffAccess.objects.filter(user=self.manager).update(grants=list(MANAGER_GRANTS))
        StaffAccess.objects.filter(user=self.employee).update(grants=["operations"])
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.override = override_settings(PRIVATE_MEDIA_ROOT=self.directory.name)
        self.override.enable()
        self.addCleanup(self.override.disable)

    def start_thread(self, work):
        result = queue.Queue()
        backend_pid = queue.Queue()

        def run():
            close_old_connections()
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT pg_backend_pid()")
                    backend_pid.put(cursor.fetchone()[0])
                    cursor.execute("SET lock_timeout = '5s'")
                result.put(work())
            except Exception as error:
                result.put(error)
            finally:
                connections.close_all()

        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        return thread, backend_pid.get(timeout=5), result

    def assert_waits_for_lock(self, pid):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            with connection.cursor() as cursor:
                cursor.execute("SELECT cardinality(pg_blocking_pids(%s))", [pid])
                if cursor.fetchone()[0] > 0:
                    return
            time.sleep(0.01)
        self.fail("The independent PostgreSQL connection did not reach the expected lock.")

    def finish_thread(self, thread, result):
        thread.join(timeout=6)
        self.assertFalse(thread.is_alive(), "Concurrent transaction failed to terminate.")
        return result.get(timeout=1)

    def test_action_shared_lock_orders_a_later_revocation(self):
        with transaction.atomic():
            lock_access(self.employee, "operations")
            thread, pid, result = self.start_thread(
                lambda: set_staff_grants(self.manager, self.employee.pk, []).grants,
            )
            self.assert_waits_for_lock(pid)
            self.assertEqual(StaffAccess.objects.get(user=self.employee).grants, ["operations"])
        self.assertEqual(self.finish_thread(thread, result), [])
        with transaction.atomic(), self.assertRaises(PermissionDenied):
            lock_access(self.employee, "operations")

    def test_revocation_winning_first_refuses_waiting_action(self):
        def action():
            with transaction.atomic():
                return lock_access(self.employee, "operations")

        with transaction.atomic():
            set_staff_grants(self.manager, self.employee.pk, [])
            thread, pid, result = self.start_thread(action)
            self.assert_waits_for_lock(pid)
        self.assertIsInstance(self.finish_thread(thread, result), PermissionDenied)

    def test_commercial_close_winning_first_is_read_after_wait(self):
        version = OperatingVersion.objects.create(
            created_by=self.manager,
            commercial_enabled=True,
            policy_approved=True,
        )
        state, _ = OperatingState.objects.get_or_create(pk=1)
        state.active_version = version
        state.save()

        def action():
            with transaction.atomic():
                return lock_operating_state()

        with transaction.atomic():
            state = OperatingState.objects.select_for_update().get(pk=1)
            state.active_version = OperatingVersion.objects.create(created_by=self.manager)
            state.save()
            thread, pid, result = self.start_thread(action)
            self.assert_waits_for_lock(pid)
        self.assertIsInstance(self.finish_thread(thread, result), CommercialOperationsDisabled)

    def ready_file(self):
        return FileObject.objects.create(
            owner=self.employee,
            purpose="avatar",
            state="ready",
            storage_key="avatars/test.webp",
            source_key="quarantine/test.upload",
            expires_at=timezone.now() + timedelta(days=1),
        )

    def test_cleanup_waiting_for_link_preserves_the_committed_reference(self):
        item = self.ready_file()
        with transaction.atomic():
            update_profile(self.employee.profile, {"avatar_file": item.public_id})
            FileObject.objects.filter(pk=item.pk).update(
                expires_at=timezone.now() - timedelta(seconds=1)
            )
            thread, pid, result = self.start_thread(lambda: cleanup_file(item.pk))
            self.assert_waits_for_lock(pid)
        self.assertFalse(self.finish_thread(thread, result))
        self.employee.profile.refresh_from_db()
        self.assertEqual(self.employee.profile.avatar_file_id, item.pk)

    def test_link_waiting_for_cleanup_cannot_reuse_the_deleted_file(self):
        item = self.ready_file()
        FileObject.objects.filter(pk=item.pk).update(
            expires_at=timezone.now() - timedelta(seconds=1)
        )
        with transaction.atomic():
            self.assertTrue(cleanup_file(item.pk))
            thread, pid, result = self.start_thread(
                lambda: update_profile(self.employee.profile, {"avatar_file": item.public_id}),
            )
            self.assert_waits_for_lock(pid)
        self.assertIsInstance(self.finish_thread(thread, result), NotFound)
        self.employee.profile.refresh_from_db()
        self.assertIsNone(self.employee.profile.avatar_file_id)

    def test_a_ban_during_google_activation_is_not_undone(self):
        waiting = User.objects.create_user(
            username="waiting", email="waiting@gmail.com", is_active=False
        )
        read, resume = threading.Event(), threading.Event()
        original = User.set_unusable_password

        def pause(user):
            read.set()
            resume.wait(timeout=3)
            original(user)

        with patch.object(User, "set_unusable_password", pause):
            thread, _, result = self.start_thread(
                lambda: get_or_create_user_from_google({"email": waiting.email})
            )
            self.assertTrue(read.wait(timeout=5))
            ban, _, banned = self.start_thread(
                lambda: User.objects.filter(pk=waiting.pk).update(is_banned=True, is_active=False)
            )
            # Unlocked, the ban commits here and activation then overwrites it.
            time.sleep(0.3)
            resume.set()
            self.finish_thread(thread, result)
            self.assertEqual(self.finish_thread(ban, banned), 1)
        waiting.refresh_from_db()
        self.assertTrue(waiting.is_banned)
        self.assertFalse(waiting.is_active)

    def test_parallel_uploads_cannot_pass_the_unused_file_limit_together(self):
        owner = User.objects.create_user(username="uploader", email="u@example.test")

        def upload():
            return create_upload(owner, ContentFile(b"x", name="a"), "avatar")

        with patch("apps.files.services.MAX_UNUSED_FILES", 1), patch(
            "apps.files.services.store_source"
        ):
            with transaction.atomic():
                upload()
                thread, pid, result = self.start_thread(upload)
                self.assert_waits_for_lock(pid)
            self.assertIsInstance(self.finish_thread(thread, result), TooManyUnusedFiles)
        self.assertEqual(FileObject.objects.filter(owner=owner).count(), 1)
