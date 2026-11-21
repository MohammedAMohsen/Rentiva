import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
from datetime import datetime, UTC

root = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
backend = root / 'backend'
out = root / 'docs/backend/reports/slice-12-evidence/system-reviewer-closure/manual-database-guide'
out.mkdir(parents=True, exist_ok=True)
guide = root / 'docs/backend/SLICE-12-LOCAL.md'
contents = guide.read_text()
blocks = re.findall(r'```bash\n(.*?)\n```', contents, flags=re.S)
create = next(b for b in blocks if "<<'PY_CREATE'" in b)
drop = next(b for b in blocks if "<<'PY_DROP'" in b)
for name, block in [('create.sh', create), ('drop.sh', drop)]:
    (out / name).write_text('set -eu\n' + block + '\n')

def run(name, filename, env):
    result = subprocess.run(['bash', '--noprofile', '--norc', str(out / filename)], cwd=backend,
                            env=env, capture_output=True, text=True)
    (out / f'{name}.txt').write_text(result.stdout + result.stderr)
    return {'exit_code': result.returncode, 'stdout': result.stdout, 'stderr': result.stderr}

record = {'at_utc': datetime.now(UTC).isoformat(), 'reviewer': '/root/s12_system_closure',
          'guide_sha256': hashlib.sha256(guide.read_bytes()).hexdigest(),
          'commands': 'Exact bash blocks extracted from SLICE-12-LOCAL.md; credentials remain inside subprocess memory.'}
created = run('create', 'create.sh', dict(os.environ))
record['create'] = created
match = re.search(r'Created disposable database: (rentiva_s12_manual_[0-9a-f]{12})', created['stdout'])
if created['exit_code'] or not match:
    (out / 'result.json').write_text(json.dumps(record, indent=2) + '\n')
    raise SystemExit('Documented CREATE failed; see preserved evidence.')
database = match[1]
record['database'] = database
try:
    from dotenv import dotenv_values
    import psycopg
    values = dotenv_values(backend / '.env')
    with psycopg.connect(dbname='postgres', user=values['DB_USER'], password=values.get('DB_PASSWORD', ''),
                         host=values.get('DB_HOST') or '', port=values.get('DB_PORT') or '5432',
                         connect_timeout=2, autocommit=True) as connection:
        record['created_database_exists'] = bool(connection.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,)).fetchone())
    import secrets, tempfile
    with tempfile.TemporaryDirectory(prefix='r12-system-doc-') as scratch:
        env = {**os.environ, 'DB_NAME': database, 'SECRET_KEY': secrets.token_urlsafe(50),
               'DEBUG': 'True', 'PRIVATE_MEDIA_ROOT': scratch+'/private', 'MEDIA_ROOT': scratch+'/public',
               'GOOGLE_CLIENT_ID': '', 'SENTRY_DSN': '', 'EMAIL_USER': '', 'EMAIL_PASS': ''}
        record['migration_and_seed'] = []
        for label, args in [
            ('migrate', ['migrate']),
            ('seed', ['shell', '-c', 'from apps.assistant_evaluation.fixture import seed_catalog; seed_catalog()']),
            ('counts', ['shell', '-c', 'import json; from apps.catalog.models import EquipmentModel; from apps.rentals.models import Unit; print(json.dumps({"models":EquipmentModel.objects.count(),"units":Unit.objects.count()}))']),
        ]:
            result = subprocess.run([str(backend/'.venv/bin/python'), 'manage.py', *args], cwd=backend,
                                    env=env, capture_output=True, text=True, timeout=120)
            (out/f'{label}.txt').write_text(result.stdout+result.stderr)
            record['migration_and_seed'].append({'command':label,'exit_code':result.returncode})
            if result.returncode: raise RuntimeError('Documented '+label+' failed; logs retained')
            if label=='counts':
                record['fixture_counts'] = json.loads(result.stdout.strip().splitlines()[-1])
                assert record['fixture_counts']=={'models':300,'units':1500}

    refused = run('refuse-ordinary-database', 'drop.sh', {**os.environ, 'DB_NAME': 'rentiva_db'})
    record['ordinary_name_refused'] = refused['exit_code'] != 0 and 'Refusing to remove' in refused['stderr']
    record['refusal'] = refused
finally:
    record['drop'] = run('drop', 'drop.sh', {**os.environ, 'DB_NAME': database})
    with psycopg.connect(dbname='postgres', user=values['DB_USER'], password=values.get('DB_PASSWORD', ''),
                         host=values.get('DB_HOST') or '', port=values.get('DB_PORT') or '5432',
                         connect_timeout=2, autocommit=True) as connection:
        record['disposable_database_removed'] = not bool(connection.execute('SELECT 1 FROM pg_database WHERE datname=%s', (database,)).fetchone())
        record['ordinary_database_still_exists'] = bool(connection.execute('SELECT 1 FROM pg_database WHERE datname=%s', ('rentiva_db',)).fetchone())
    record['passed'] = (record.get('created_database_exists') and record.get('ordinary_name_refused')
                        and record['drop']['exit_code'] == 0 and record['disposable_database_removed']
                        and record['ordinary_database_still_exists'] and all(x['exit_code']==0 for x in record['migration_and_seed']))
    (out / 'result.json').write_text(json.dumps(record, indent=2) + '\n')
print(json.dumps({k: v for k, v in record.items() if k not in ('create', 'drop', 'refusal')}, indent=2))
raise SystemExit(0 if record['passed'] else 1)
