"""Watch a live checkout with the semantic canary and capture an incident on silent failure.

Read-only: it only calls POST /api/checkout (a calculation, no state change). It never
posts to GitLab, deploys, or rolls back; hand the incident to the operator bridge.
"""
import argparse
import json
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.canary import run_canary, incident_from_canary
from scripts.verify_live import NoRedirect


def http_probe(url, open_request=None):
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Use an HTTP(S) service origin without credentials or query parameters')
    opener = open_request or build_opener(NoRedirect()).open

    def probe(**inputs):
        request = Request(url.rstrip('/') + '/api/checkout', data=json.dumps(inputs).encode(),
                          headers={'Content-Type': 'application/json'})
        with opener(request, timeout=10) as response:
            raw = response.read(65537)
        if len(raw) > 65536:
            raise ValueError('Response exceeds size limit')
        return json.loads(raw).get('charged_cents')
    return probe


def watch(probe, target, output, interval=60, max_runs=1, sleep=time.sleep):
    """Return the first incident (and save it), or None if every run was healthy."""
    for run in range(max_runs):
        report = run_canary(probe)
        print(json.dumps({'run': run + 1, 'checks': report['checks'], 'failed': report['failed']}), flush=True)
        if not report['passed']:
            incident = incident_from_canary(report, target)
            path = Path(output)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(incident, indent=2))
            return incident
        if run + 1 < max_runs:
            sleep(interval)
    return None


def selftest(targets=None):
    """Run the canary in-process against each target's correct and seeded-defective implementation."""
    import importlib
    from scripts.targets import TARGETS
    out = {}
    for target in (targets or TARGETS.values()):
        good = getattr(importlib.import_module(target.module), target.function)
        bad = getattr(importlib.import_module('fixtures.defective_' + target.id), target.function)
        out[target.id] = {name: run_canary(fn, spec=target) for name, fn in (('correct', good), ('seeded_defect', bad))}
    return out


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url', nargs='?')
    parser.add_argument('--interval', type=int, default=60)
    parser.add_argument('--max-runs', type=int, default=1)
    parser.add_argument('--output', default='artifacts/canary-incident.json')
    parser.add_argument('--selftest', action='store_true', help='no network: prove the canary separates good from defective code')
    args = parser.parse_args()
    try:
        if args.selftest:
            summary = {tid: {name: {'checks': r['checks'], 'failed': r['failed'], 'passed': r['passed']} for name, r in runs.items()}
                       for tid, runs in selftest().items()}
            print(json.dumps(summary, indent=2))
            raise SystemExit(0 if all(v['correct']['passed'] and not v['seeded_defect']['passed'] for v in summary.values()) else 1)
        if not args.url or not 1 <= args.max_runs <= 1000 or not 1 <= args.interval <= 3600:
            raise ValueError('Provide a URL, 1-1000 runs and a 1-3600 second interval')
        incident = watch(http_probe(args.url), args.url.rstrip('/'), args.output, args.interval, args.max_runs)
        if incident:
            print(json.dumps({'status': 'incident_captured', 'output': args.output, 'failed': incident['failed'],
                              'suspected_pattern': incident['suspected_pattern'],
                              'next': 'Review the incident, then hand it to the Duo flow. This script changes nothing.'}, indent=2))
            raise SystemExit(2)
        print(json.dumps({'status': 'healthy'}))
    except (OSError, ValueError) as exc:
        print(json.dumps({'status': 'blocked', 'error': type(exc).__name__, 'message': str(exc)}, indent=2))
        raise SystemExit(1)
