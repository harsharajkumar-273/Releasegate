"""Scheduled read-only semantic checks of the fixed public demo; no repair trigger."""
import json
from datetime import datetime, timezone
from pathlib import Path
from app.canary import run_canary
from scripts.canary import http_probe
from scripts.targets import CHECKOUT, REFUND

ORIGIN = 'https://checkout-release-recovery-16890129443.us-central1.run.app'


def check(probe_factory=http_probe):
    reports = []
    for target in (CHECKOUT, REFUND):
        endpoint = target.endpoint or {'path': '/api/checkout', 'result_key': 'charged_cents'}
        probe = probe_factory(ORIGIN, path=endpoint['path'], result_key=endpoint['result_key'])
        reports.append(run_canary(probe, samples=8, spec=target))
    return {'schema_version': 1, 'checked_at': datetime.now(timezone.utc).isoformat(),
            'origin': ORIGIN, 'passed': all(row['passed'] for row in reports),
            'targets': reports,
            'scope': 'Fresh scheduled HTTP semantic probes. No agent, release, merge or deployment actions.'}


if __name__ == '__main__':
    report = check()
    output = Path('artifacts/live-canary.json')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    raise SystemExit(0 if report['passed'] else 1)
