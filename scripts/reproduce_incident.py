"""Replay exported local incident evidence. No repair or agent execution."""
import argparse
import json
from pathlib import Path
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.controller import seeded_defect


def reproduce(incident):
    if incident.get('schema_version') != 1 or incident.get('mode') != 'local':
        raise ValueError('Only schema v1 local incidents are supported')
    failures = incident.get('failures')
    if not isinstance(failures, list) or not failures:
        raise ValueError('Incident must include at least one failed contract')
    rows = []
    for case in failures:
        keys = ('subtotal_cents', 'discount_percent', 'tax_percent', 'expected_cents', 'actual_cents')
        if any(type(case.get(key)) is not int for key in keys):
            raise ValueError('Contract inputs and observations must be integer cents/rates')
        inputs = {key: case[key] for key in keys[:3]}
        actual = seeded_defect(**inputs)
        rows.append({'name': case['name'], 'expected_cents': case['expected_cents'], 'observed_cents': actual, 'reproduced': actual == case['actual_cents'] and actual != case['expected_cents']})
    return {'reproduced': all(row['reproduced'] for row in rows), 'results': rows}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('incident')
    args = parser.parse_args()
    try:
        result = reproduce(json.loads(Path(args.incident).read_text()))
    except (ValueError, KeyError, TypeError, OSError) as exc:
        result = {'reproduced': False, 'error': str(exc)}
    print(json.dumps(result, indent=2))
    raise SystemExit(0 if result['reproduced'] else 1)
