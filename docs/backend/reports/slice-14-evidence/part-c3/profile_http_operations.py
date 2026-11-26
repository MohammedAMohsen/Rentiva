"""Profile authenticated HTTP using middleware confined to disposable lab settings."""

import argparse
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[5]
sys.path.insert(0, str(ROOT / "backend/scripts"))
import verify_slice07  # noqa: E402
from verify_slice01 import Client, run  # noqa: E402

PROBE = '''
import cProfile
import json
import pstats
from time import perf_counter
from django.db import connection

class Middleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path != '/api/v1/staff/today/':
            return self.get_response(request)
        queries = []
        def execute(call, sql, params, many, context):
            start = perf_counter()
            try:
                return call(sql, params, many, context)
            finally:
                queries.append(round((perf_counter() - start) * 1000, 3))
        profiler = cProfile.Profile()
        start = perf_counter()
        with connection.execute_wrapper(execute):
            response = profiler.runcall(self.get_response, request)
        stats = pstats.Stats(profiler)
        functions = sorted(stats.stats.items(), key=lambda item:item[1][3], reverse=True)[:30]
        record = {'total_ms': round((perf_counter()-start)*1000, 3),
                  'sql_ms': queries, 'status': response.status_code,
                  'functions': [{'module': key[0], 'line': key[1], 'function':key[2],
                                 'calls': value[1], 'self_ms':round(value[2]*1000,3),
                                 'cumulative_ms':round(value[3]*1000,3)}
                                for key,value in functions]}
        print('RENTIVA_HTTP_PROFILE ' + json.dumps(record), flush=True)
        return response
'''


def profile(port, ops, finance, revision, report):
    from django.db import connection
    from rest_framework_simplejwt.tokens import AccessToken

    from apps.accounts.models import User
    from apps.catalog.models import EquipmentModel
    from apps.rentals.booking_fixtures import next_rental_day

    verify_slice07.seed_benchmark_catalog()
    models = list(EquipmentModel.objects.filter(slug__startswith="bench-").order_by("pk"))
    owner = User.objects.get(username="fixture100")
    verify_slice07.seed_booking_history(owner, revision.quote, models, next_rental_day(5))
    entries = verify_slice07.seed_large_ledger(owner, finance)
    report["fixture"].update(models=300, units=1500, historical_bookings=5000,
                             ledger_entries=entries)
    with connection.cursor() as cursor:
        cursor.execute("ANALYZE")
    client = Client(f"http://127.0.0.1:{port}", str(AccessToken.for_user(ops)))
    for _ in range(5):
        if client.request("GET", "/api/v1/staff/today/")[0] != 200:
            raise AssertionError("Authenticated HTTP profile failed.")


def scenario(proxy_port, web_port, manager, check, report, functional_only):
    with patch.object(verify_slice07, "benchmark", profile):
        verify_slice07.scenario(proxy_port, web_port, manager, check, report, False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Use a fresh output path.")
    original = Path.write_text

    def write(path, value, *positional, **kwargs):
        if path.name == "slice01_lab_settings.py":
            original(path.parent / "operations_probe.py", PROBE)
            value += "\nMIDDLEWARE.insert(0, 'operations_probe.Middleware')\n"
        return original(path, value, *positional, **kwargs)

    os.environ.update(ISOLATED_TOPUPS="true", ISOLATED_INSPECTION_PHOTOS="true")
    with patch.object(Path, "write_text", write):
        run(output, catalog_scenario=scenario, scenario_name="slice07")
    records = [json.loads(line.split("RENTIVA_HTTP_PROFILE ", 1)[1])
               for line in output.with_name(output.stem + "-web.txt").read_text().splitlines()
               if line.startswith("RENTIVA_HTTP_PROFILE ")]
    (output.parent / "http-profile.json").write_text(json.dumps(records, indent=2) + "\n")
