import hashlib
import json
import os
import subprocess
import sys
import uuid
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter

import psycopg
from dotenv import dotenv_values
from psycopg import sql

root = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
backend = root / 'backend'
output = Path(sys.argv[1]).resolve()
output.mkdir(parents=True, exist_ok=True)
values = {**dotenv_values(backend / '.env'), **os.environ}
name = f'rentiva_review11_gate_{uuid.uuid4().hex[:10]}'
options = dict(user=values['DB_USER'], password=values.get('DB_PASSWORD', ''),
               host=values.get('DB_HOST', ''), port=values.get('DB_PORT', '5432'), connect_timeout=2)
assert options['host'] in ('', 'localhost', '127.0.0.1') or options['host'].startswith('/')
env = {**os.environ, 'DB_NAME': name, 'AXES_ENABLED': 'False', 'PRIVATE_MEDIA_ROOT': f'/tmp/{name}_private',
       'GOOGLE_CLIENT_ID': '', 'SENTRY_DSN': ''}
python = str(backend / '.venv/bin/python')
report = dict(status='not_passed', started_at_utc=datetime.now(UTC).isoformat(),
              database=name, test_database=f'test_{name}', results=[])


def source_hashes():
    changed = subprocess.check_output(['git', 'diff', '--name-only', '539bb00e08d1f66a5062aae5cf32af4f6a186f17'], cwd=root, text=True).splitlines()
    new = subprocess.check_output(['git', 'ls-files', '--others', '--exclude-standard'], cwd=root, text=True).splitlines()
    return {p: hashlib.sha256((root / p).read_bytes()).hexdigest() for p in sorted(set(changed + new))
            if (root / p).is_file() and (p.startswith(('backend/', 'deploy/', 'postman/', '.github/'))
              or p in ('docs/backend/openapi.yaml', 'README.md', 'VARIABLES.md', 'CHANGES-FROM-STARTER.md', 'DEPLOY.md', 'docs/backend/SLICE-11-LOCAL.md'))}


def command(label, argv, extra=None):
    instant = perf_counter()
    with (output / f'{label}.txt').open('w') as stream:
        completed = subprocess.run(argv, cwd=backend, env={**env, **(extra or {})}, stdout=stream, stderr=subprocess.STDOUT)
    result = dict(check=label, command=argv, environment={'DB_NAME': name, **(extra or {})},
                  exit_code=completed.returncode, seconds=round(perf_counter() - instant, 3), log=f'{label}.txt')
    report['results'].append(result)
    (output / 'gate.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: result[k] for k in ('check', 'exit_code', 'seconds')}), flush=True)
    if completed.returncode:
        raise RuntimeError(f'{label} failed with exit {completed.returncode}')


before = source_hashes()
created = False
try:
    with psycopg.connect(dbname='postgres', autocommit=True, **options) as admin:
        admin.execute(sql.SQL('CREATE DATABASE {}').format(sql.Identifier(name)))
        created = True
    command('setup-migrate', [python, 'manage.py', 'migrate', '--noinput'])
    report['setup'] = report['results'].pop()
    command('compile', [python, 'manage.py', 'compilemessages', '--ignore=.venv'])
    command('ruff', [str(backend / '.venv/bin/ruff'), 'check', '.'])
    command('migrations', [python, 'manage.py', 'makemigrations', '--check', '--dry-run'])
    command('openapi', [python, 'manage.py', 'spectacular', '--validate', '--fail-on-warn', '--file', str(output / 'openapi.yaml')])
    command('tests-default', [python, 'manage.py', 'test', '--noinput'], {'AXES_ENABLED': 'False'})
    command('tests-axes', [python, 'manage.py', 'test', '--noinput'], {'AXES_ENABLED': 'True'})
    command('deploy', [python, 'manage.py', 'check', '--deploy', '--fail-level', 'ERROR'], {'DEBUG': 'False', 'ALLOWED_HOSTS': 'example.com', 'AXES_ENABLED': 'False'})
    command('deploy-axes', [python, 'manage.py', 'check', '--deploy', '--fail-level', 'ERROR'], {'DEBUG': 'False', 'ALLOWED_HOSTS': 'example.com', 'AXES_ENABLED': 'True'})
    command('pip-check', [python, '-m', 'pip', 'check'])
    command('audit', [str(backend / '.venv/bin/pip-audit'), '--strict', '-r', 'requirements.txt', '--cache-dir', f'/tmp/{name}_audit', '--progress-spinner', 'off', '--timeout', '60'])
    report['status'] = 'passed'
except BaseException as error:
    report['failure'] = f'{type(error).__name__}: {error}'
    raise
finally:
    after = source_hashes()
    report['source_before'] = before
    report['source_after'] = after
    report['changed_source_files'] = sorted(p for p in set(before) | set(after) if before.get(p) != after.get(p))
    if report['changed_source_files']:
        report['status'] = 'source_changed'
    if created:
        with psycopg.connect(dbname='postgres', autocommit=True, **options) as admin:
            admin.execute(sql.SQL('DROP DATABASE {}').format(sql.Identifier(name)))
        report['disposable_database_removed'] = True
    report['finished_at_utc'] = datetime.now(UTC).isoformat()
    (output / 'gate.json').write_text(json.dumps(report, indent=2) + '\n')
