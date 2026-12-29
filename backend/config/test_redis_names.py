import json
import os
import subprocess
import sys

from django.conf import settings
from django.test import SimpleTestCase

READ_SETTINGS = """
import json
from config import settings as s
print(json.dumps({
    "cache": s.CACHES["default"].get("KEY_PREFIX"),
    "queue": s.CELERY_TASK_DEFAULT_QUEUE,
    "broker": s.CELERY_BROKER_TRANSPORT_OPTIONS.get("global_keyprefix"),
    "results": s.CELERY_RESULT_BACKEND_TRANSPORT_OPTIONS.get("global_keyprefix"),
}))
"""


class RedisNamesTests(SimpleTestCase):
    def test_every_redis_use_carries_the_project_name(self):
        # Tests replace the Redis cache with a local one, so the real values are
        # visible only in a process that is not a test run.
        environment = {**os.environ, "DEBUG": "True"}
        environment.pop("PYTEST_VERSION", None)
        result = subprocess.run(
            [sys.executable, "-c", READ_SETTINGS],
            cwd=settings.BASE_DIR,
            env=environment,
            capture_output=True,
            text=True,
            check=True,
            timeout=30,
        )
        self.assertEqual(
            json.loads(result.stdout.splitlines()[-1]),
            {"cache": "rentiva", "queue": "rentiva", "broker": "rentiva:", "results": "rentiva:"},
        )
