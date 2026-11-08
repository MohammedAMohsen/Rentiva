# Stage 05 entry baseline

Verified on 2026-11-07 against `66aca8d0332da2dd6417b6407fce5e7f58373350`, before any domain implementation. The initially clean `main` and `origin/main` were equal with ahead/behind `0/0`; a live read of `refs/heads/main` returned the same SHA. No Git mutation/publication was performed.

The local runtime is Python 3.14.4 / PostgreSQL 18.6. Tests created/destroyed isolated `test_rentiva_db`; the existing development database was not recreated. No production migration or live provider operation ran. Historical stage 04 remote CI evidence is in [REPOSITORY.md](../starter/REPOSITORY.md); this is a new **local** baseline, not a new remote CI run.

From `backend/`, using the existing `.venv/bin/` tools:

| Command | Exit | Actual result/output |
|---|---:|---|
| `python manage.py compilemessages --ignore=.venv` | 0 | [Catalog current](baseline/compilemessages.txt) |
| `ruff check .` | 0 | [All checks passed](baseline/ruff.txt) |
| `python manage.py makemigrations --check --dry-run` | 0 | [No changes detected](baseline/migration-drift.txt) |
| `python manage.py test --noinput` | 0 | [169 tests; OK, two original Axes skips](baseline/tests-default.txt) |
| `AXES_ENABLED=True python manage.py test --noinput` | 0 | [169 tests; OK, no skips](baseline/tests-axes.txt) |
| `DEBUG=False ALLOWED_HOSTS=example.com python manage.py check --deploy --fail-level ERROR` | 0 | [No errors; inherited warnings](baseline/deploy-check.txt) |
| `DEBUG=False ALLOWED_HOSTS=example.com AXES_ENABLED=True python manage.py check --deploy --fail-level ERROR` | 0 | [No errors; inherited warnings](baseline/deploy-check-axes.txt) |
| `python -m pip check` | 0 | [No broken requirements](baseline/pip-check.txt) |
| `pip-audit -r requirements.txt --cache-dir /tmp/rentiva-audit-cache --progress-spinner off` | 0 | [No known vulnerabilities found](baseline/audit.txt), no exclusions |

Exact absolute executable paths, explicit environment overrides, durations, runtime and Git checkpoint are in [BASELINE-RESULTS.json](BASELINE-RESULTS.json). The audit used public PyPI and a temporary cache; no dependency was changed.

Both production-setting checks still emit the three inherited `drf_spectacular.W001` JWT/Bearer warnings. The existing Axes W006 suppression is unchanged. Readiness failure-injection tests deliberately log 503 responses; the complete test runner results above passed. This gate does not prove real Redis-outage behavior, a running worker, avatar behavior, deployment or future domain correctness.

The first sandboxed attempt could not access PostgreSQL's Unix socket, before executing tests; its migration command also warned that history could not be checked. Preserve [that attempt](BASELINE-SANDBOX-RESULTS.json) and its `baseline-sandbox/` outputs separately. An authorized rerun with local socket/network access completed the whole gate; only that full run defines the passing baseline. No application/test/security setting was changed to make the checks pass.
