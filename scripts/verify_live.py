"""Verify real HTTP checkout responses against independent contract fixtures."""
import argparse
import json
from urllib.request import Request, urlopen
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.verifier import CASES

parser = argparse.ArgumentParser()
parser.add_argument('url')
args = parser.parse_args()
results = []
for case in CASES:
    inputs = {k: case[k] for k in ('subtotal_cents', 'discount_percent', 'tax_percent')}
    try:
        request = Request(args.url.rstrip('/') + '/api/checkout', data=json.dumps(inputs).encode(), headers={'Content-Type': 'application/json'})
        with urlopen(request, timeout=10) as response:
            observed = json.load(response)
        results.append({**case, **observed, 'passed': observed['charged_cents'] == case['expected_cents']})
    except Exception as exc:
        results.append({**case, 'passed': False, 'error': type(exc).__name__})
print(json.dumps({'results': results, 'passed': all(r['passed'] for r in results)}, indent=2))
raise SystemExit(0 if all(r['passed'] for r in results) else 1)
