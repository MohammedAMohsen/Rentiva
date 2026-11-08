import datetime
import json
import os
from pathlib import Path
import subprocess
import time

root = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
evidence = root / 'docs/backend/reviews/slice-01-review-3-evidence'
name = 'gate'
out = evidence / name
out.mkdir(parents=True, exist_ok=False)
prior = json.loads((root / 'docs/backend/reports/slice-01-evidence/gate-reviewed-final-results.json').read_text())
result = {
    'started_at_utc': datetime.datetime.now(datetime.UTC).isoformat(),
    'head': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True).strip(),
    'results': [],
}
for check in prior['results']:
    env = os.environ.copy()
    env.update(check['overrides'])
    if check['name'] == 'openapi':
        check['command'][-1] = str(out / 'openapi.yaml')
    if check['name'] == 'audit':
        check['command'][check['command'].index('--cache-dir') + 1] = '/tmp/rentiva-review3-audit-cache'
        env['PIP_CACHE_DIR'] = '/tmp/rentiva-review3-pip-cache'
    started = time.monotonic()
    proc = subprocess.run(check['command'], cwd=root / 'backend', env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    (out / (check['name'] + '.txt')).write_text(proc.stdout)
    item = {key: check[key] for key in ('name', 'command', 'overrides')}
    item.update(exit_code=proc.returncode, seconds=round(time.monotonic() - started, 2),
                output=f"{name}/{check['name']}.txt")
    result['results'].append(item)
    (evidence / (name + '-results.json')).write_text(json.dumps(result, indent=2) + '\n')
    print(check['name'], proc.returncode, item['seconds'], flush=True)
result['finished_at_utc'] = datetime.datetime.now(datetime.UTC).isoformat()
result['gate_status'] = 'passed' if all(item['exit_code'] == 0 for item in result['results']) else 'not_passed'
(evidence / (name + '-results.json')).write_text(json.dumps(result, indent=2) + '\n')
print(result['gate_status'], flush=True)
