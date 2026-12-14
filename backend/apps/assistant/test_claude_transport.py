import json
import subprocess
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from .adapter import AdapterFailure
from .claude import post_messages


@override_settings(ANTHROPIC_API_KEY="test-credential")
class ClaudeTransportTests(SimpleTestCase):
    def test_key_is_sent_through_pipe_and_timeout_covers_child_request(self):
        with patch("apps.assistant.provider_http.subprocess.run") as run:
            run.side_effect = subprocess.TimeoutExpired(["python"], 0.5)
            with self.assertRaisesMessage(AdapterFailure, "timeout"):
                post_messages({"model": "fixture"}, 0.5)

        args, options = run.call_args
        self.assertNotIn("test-credential", " ".join(args[0]))
        self.assertNotIn("ANTHROPIC_API_KEY", options["env"])
        self.assertEqual(json.loads(options["input"])["key"], "test-credential")
        self.assertEqual(options["timeout"], 0.5)
        self.assertEqual(options["stderr"], subprocess.DEVNULL)

    def test_provider_throttle_uses_existing_busy_fallback(self):
        with patch("apps.assistant.provider_http.subprocess.run") as run:
            run.return_value.stdout = b'{"status": 429}'
            with self.assertRaisesMessage(AdapterFailure, "assistant_busy"):
                post_messages({"model": "fixture"}, 0.5)
