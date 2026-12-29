import importlib.util
import os
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase


class PrivateMonitoringTests(SimpleTestCase):
    def test_enabled_monitoring_redacts_private_references_without_body_or_locals(self):
        path = Path(__file__).with_name("settings.py")
        spec = importlib.util.spec_from_file_location("slice01_monitoring_settings", path)
        module = importlib.util.module_from_spec(spec)
        with (
            patch.dict(
                os.environ,
                {
                    "SENTRY_DSN": "https://public@example.invalid/1",
                    "DEBUG": "False",
                    # A developer's .env turns this on, and a server refuses it.
                    "DEMO_MODE": "False",
                    "ALLOWED_HOSTS": "example.com",
                    "PRIVATE_MEDIA_ROOT": "/tmp/rentiva-monitor-private",
                },
            ),
            patch("sys.argv", ["manage.py", "check"]),
            patch("sentry_sdk.init") as initialize,
        ):
            spec.loader.exec_module(module)
        options = initialize.call_args.kwargs
        self.assertFalse(options["send_default_pii"])
        self.assertFalse(options["include_local_variables"])
        self.assertEqual(options["max_request_body_size"], "never")
        assistant = {
            "request": {
                "url": "https://local/api/v1/assistant/suggestions/",
                "data": "private-task",
            },
            "exception": {"values": [{"type": "ValueError", "value": "private-task"}]},
            "extra": {"body": "private-task"},
        }
        self.assertNotIn("private-task", repr(options["before_send"](assistant, {})))
        event = {
            "request": {
                "headers": {"X-File-Reference": "private-header", "Authorization": "private-token"},
                "data": {
                    "reference": "private-invite",
                    "nested": {"download_reference": "private-url"},
                },
                "cookies": {"rentiva_refresh": "private-refresh"},
            },
            "extra": {"storage_key": "private-object", "source_key": "private-source"},
        }
        options["event_scrubber"].scrub_event(event)
        for value in (
            "private-header",
            "private-token",
            "private-invite",
            "private-url",
            "private-refresh",
            "private-object",
            "private-source",
        ):
            self.assertNotIn(value, repr(event))
