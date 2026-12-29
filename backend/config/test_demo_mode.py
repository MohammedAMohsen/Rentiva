"""Demo mode opens invented money, so a live server must refuse to start with it."""

import json
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

READ_SETTINGS = """
import json
from config import settings as s
print(json.dumps({"demo": s.DEMO_MODE, "email": s.EMAIL_BACKEND}))
"""
SMTP = "django.core.mail.backends.smtp.EmailBackend"
FILES = "django.core.mail.backends.filebased.EmailBackend"


class DemoModeStartupTests(SimpleTestCase):
    def start(self, **values):
        # A separate process without .env: only the values below decide.
        environment = {
            "PATH": os.environ["PATH"],
            "PYTHON_DOTENV_DISABLED": "1",
            "SECRET_KEY": "demo-mode-test",
            "ALLOWED_HOSTS": "example.com",
            "DB_NAME": "unused",
            "DB_USER": "unused",
            "PRIVATE_MEDIA_ROOT": "/tmp/rentiva-demo-mode-private",
            "EMAIL_USER": "sender@example.com",
            **values,
        }
        return subprocess.run(
            [sys.executable, "-c", READ_SETTINGS],
            cwd=settings.BASE_DIR,
            env=environment,
            capture_output=True,
            text=True,
            timeout=30,
        )

    def started(self, **values):
        result = self.start(**values)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout.splitlines()[-1])

    def assert_refused(self, result, *parts):
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("ImproperlyConfigured", result.stderr)
        for part in parts:
            self.assertIn(part, result.stderr)

    def test_a_live_server_refuses_demo_mode_and_says_how_to_fix_it(self):
        self.assert_refused(
            self.start(DEMO_MODE="True", DEBUG="False"),
            "DEMO_MODE=True cannot run with DEBUG=False", "set DEMO_MODE=False in .env",
        )

    def test_demo_mode_refuses_a_database_on_another_machine(self):
        self.assert_refused(
            self.start(DEMO_MODE="True", DEBUG="True", DB_HOST="db.example.com"),
            "DB_HOST is db.example.com", "Set DB_HOST=127.0.0.1 in .env",
        )

    def test_demo_mode_refuses_other_ways_to_reach_another_machine(self):
        for values, part in (
            ({"DB_HOST": "/tmp,db.example.com"}, "DB_HOST is /tmp,db.example.com"),
            ({"DB_HOST": "", "PGHOST": "db.example.com"}, "DB_HOST is db.example.com"),
            ({"DB_HOST": "127.0.0.1", "PGHOSTADDR": "192.0.2.1"}, "Remove PGHOSTADDR"),
            ({"DB_HOST": "127.0.0.1", "PGSERVICE": "live"}, "Remove PGSERVICE"),
        ):
            with self.subTest(values=values):
                self.assert_refused(self.start(DEMO_MODE="True", DEBUG="True", **values), part)

    def test_demo_mode_starts_on_this_machine_and_keeps_mail_in_files(self):
        for host in ("", "localhost", "127.0.0.1", "::1", "/var/run/postgresql"):
            with self.subTest(host=host):
                self.assertEqual(
                    self.started(DEMO_MODE="True", DEBUG="True", DB_HOST=host),
                    {"demo": True, "email": FILES},
                )

    def test_real_mail_in_demo_mode_is_an_explicit_choice(self):
        self.assertEqual(
            self.started(DEMO_MODE="True", DEBUG="True", DEMO_SMTP="True"),
            {"demo": True, "email": SMTP},
        )

    def test_demo_mode_is_off_unless_asked_for(self):
        self.assertEqual(self.started(DEBUG="False"), {"demo": False, "email": SMTP})

    def test_the_mail_simulator_needs_demo_mode(self):
        self.assert_refused(
            self.start(DEBUG="False", NOTIFICATION_FAKE_ROOT="/tmp/unused"),
            "Remove NOTIFICATION_FAKE_ROOT",
        )
