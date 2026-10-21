"""Verify real HTTP checkout responses; optional in-memory Cloud Run identity."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.verifier import CASES


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def verify_http(url, token=None, open_request=None):
    parsed = urlsplit(url)
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Use a service origin without credentials or query parameters')
    if token and (parsed.scheme != 'https' or not parsed.hostname or not parsed.hostname.endswith('.run.app')):
        raise ValueError('Cloud identity is restricted to HTTPS run.app service URLs')
    if not token and parsed.scheme not in ('http','https'):
        raise ValueError('HTTP or HTTPS URL required')
    opener = open_request or build_opener(NoRedirect()).open
    results=[]
    for case in CASES:
        inputs={key:case[key] for key in ('subtotal_cents','discount_percent','tax_percent')}
        headers={'Content-Type':'application/json'}
        if token: headers['Authorization']='Bearer '+token
        try:
            request=Request(url.rstrip('/')+'/api/checkout',data=json.dumps(inputs).encode(),headers=headers)
            with opener(request,timeout=10) as response:
                raw=response.read(65537)
                if len(raw)>65536: raise ValueError('Response exceeds size limit')
                observed=json.loads(raw)
            amount=observed.get('charged_cents')
            results.append({**case,'actual_cents':amount,'passed':type(amount) is int and amount==case['expected_cents']})
        except Exception as exc:
            # Do not include headers, credentials, or arbitrary server text.
            results.append({**case,'passed':False,'error':type(exc).__name__})
    return {'results':results,'passed':all(row['passed'] for row in results)}


def developer_identity():
    result=subprocess.run(['gcloud','auth','print-identity-token'],text=True,capture_output=True,timeout=30)
    if result.returncode or not result.stdout.strip():
        raise RuntimeError('Cloud identity unavailable; sign in locally and check Cloud Run Invoker access')
    return result.stdout.strip()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--authenticated',action='store_true')
    args=parser.parse_args()
    try:
        result=verify_http(args.url,developer_identity() if args.authenticated else None)
    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
        result={'passed':False,'error':type(exc).__name__}
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['passed'] else 1)
