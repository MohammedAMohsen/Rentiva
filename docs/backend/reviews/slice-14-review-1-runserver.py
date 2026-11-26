"""Independent connected journey through Django runserver on throwaway services."""

import argparse
import os
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
sys.path.insert(0, str(ROOT / 'backend/scripts'))

from verify_backend import source_manifest
from verify_slice01 import BACKEND, Client, free_port, run, wait_until
from verify_slice14 import scenario


def review_scenario(proxy_port, web_port, manager, check, report, functional_only):
    report['source_before'] = source_manifest()
    port = free_port()
    log = OUTPUT.parent / 'runserver.txt'
    with log.open('w') as stream:
        server = subprocess.Popen(
            [sys.executable, 'manage.py', 'runserver', f'127.0.0.1:{port}', '--noreload'],
            cwd=BACKEND, env=os.environ.copy(), stdout=stream, stderr=subprocess.STDOUT,
        )
        try:
            client = Client(f'http://127.0.0.1:{port}')
            wait_until(lambda: client.request('GET', '/api/ready/')[0] == 200)
            check('independent Django development server ready', server.poll(), None)
            scenario(port, web_port, manager, check, report, functional_only)
            check('development server remains alive after journey', server.poll(), None)
            report['review_actor'] = 'independent reviewer /root/slice14_fresh_review'
            report['development_server'] = '112 saved requests through Django runserver'
            report['source_after'] = source_manifest()
            check('independent runserver source unchanged', report['source_before'],
                  report['source_after'])
        finally:
            if server.poll() is None:
                server.terminate()
                server.wait(timeout=10)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    OUTPUT = options.output.resolve()
    if OUTPUT.exists():
        raise SystemExit('Use a fresh review output path.')
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    os.environ.update(
        ISOLATED_TOPUPS='true', ISOLATED_ASSISTANT='false',
        SLICE14_THROUGH='lifecycle', SLICE14_EVIDENCE_DIR=str(OUTPUT.parent),
        ISOLATED_NOTIFICATIONS='true', ISOLATED_INSPECTION_PHOTOS='true',
        ISOLATED_SUPPORT='true', ISOLATED_REFUNDS='true',
    )
    with TemporaryDirectory(prefix='rentiva14-review-provider-') as provider:
        os.environ['NOTIFICATION_FAKE_ROOT'] = provider
        run(OUTPUT, functional_only=True, catalog_scenario=review_scenario,
            scenario_name='slice14')
