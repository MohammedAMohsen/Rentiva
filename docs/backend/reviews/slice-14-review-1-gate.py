"""Execute the project gate and journeys as the independent final reviewer."""

import argparse
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path('/home/mohammed/MyFiles/Projects/Django/Rentiva')
sys.path.insert(0, str(ROOT / 'backend/scripts'))

from verify_backend import gate, journeys, local_connection, save, source_manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--phase', choices=('gate', 'journeys', 'all'), default='all')
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    values, connection = local_connection()
    secrets = [values.get(name, '') for name in ('SECRET_KEY', 'DB_PASSWORD', 'EMAIL_PASS')]
    output = options.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    report = {
        'actor': 'independent reviewer /root/slice14_fresh_review',
        'harness': 'Unmodified project gate/journey functions, executed by reviewer',
        'phase': options.phase,
        'started_at_utc': datetime.now(UTC).isoformat(),
        'passed': False,
        'commands': [],
        'source_before': source_manifest(),
    }
    try:
        for phase, execute in (('gate', gate), ('journeys', journeys)):
            if options.phase not in (phase, 'all'):
                continue
            directory = output / phase
            directory.mkdir()
            args = (os.environ.copy(), directory, secrets, report)
            execute(*args, connection) if phase == 'gate' else execute(*args)
        report['passed'] = True
    finally:
        report['source_after'] = source_manifest()
        report['source_stable'] = report['source_before'] == report['source_after']
        report['passed'] = report['passed'] and report['source_stable']
        report['finished_at_utc'] = datetime.now(UTC).isoformat()
        report['running'] = None
        save(output / 'results.json', report)
        for phase in ('gate', 'journeys'):
            if (output / phase).is_dir():
                save(output / phase / 'results.json', report)
        print(json.dumps({'passed': report['passed'],
                          'source_stable': report['source_stable']}), flush=True)
    if not report['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
