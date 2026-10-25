"""Read-only release check for the visitor demo. No GitLab, IAM or routing writes.

Checks real assets, bounded calculator inputs, and production configuration.
Does not invoke mutation endpoints or an agent; rejects redirects and credential URLs.
"""
import argparse
import json
import sys
from datetime import datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request,build_opener
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.verify_live import NoRedirect,developer_identity


def verify_demo(origin,token=None,open_request=None):
    parsed=urlsplit(origin)
    if (parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password
            or parsed.path not in ('','/') or parsed.query or parsed.fragment):
        raise ValueError('Supply a service origin without a path, credentials, query or fragment')
    if token and (parsed.scheme!='https' or not parsed.hostname.endswith('.run.app')):
        raise ValueError('Cloud identity is restricted to HTTPS run.app service origins')
    opener=open_request or build_opener(NoRedirect()).open
    checks=[]
    def request(path,inputs=None):
        headers={'Content-Type':'application/json'}
        if token:headers['Authorization']='Bearer '+token
        req=Request(origin.rstrip('/')+path,headers=headers,
                    data=None if inputs is None else json.dumps(inputs).encode())
        with opener(req,timeout=10) as response:raw=response.read(250001)
        if len(raw)>250000:raise ValueError('Response exceeds limit')
        return raw
    def check(name,read,accept):
        try:
            value=read();passed=accept(value) is True
            checks.append({'name':name,'passed':passed})
        except Exception as exc:
            checks.append({'name':name,'passed':False,'error':type(exc).__name__})
    check('Visitor form is published',lambda:request('/'),lambda raw:b'id="challenge-form"' in raw)
    check('Visitor script is served',lambda:request('/challenge.js'),lambda raw:b'ChallengeMath' in raw)
    check('Production release controls disabled',lambda:json.loads(request('/api/deployment')),
          lambda data:data.get('demo_enabled') is False)
    check('No public release token',lambda:json.loads(request('/api/state')),
          lambda data:'release_token' not in data)
    for target,rows in (
        ('checkout',[(10000,20,10),(1,50,0),(76543,37,18),(10000000,100,100)]),
        ('refund',[(10000,1,3),(1,1,2),(12345,7,31),(10000000,366,366)])):
        keys=('subtotal_cents','discount_percent','tax_percent') if target=='checkout' else ('paid_cents','days_used','days_total')
        result_key='charged_cents' if target=='checkout' else 'refund_cents'
        for index,row in enumerate(rows):
            a,b,c=row
            expected=(a*(100-b)*(100+c)+5000)//10000 if target=='checkout' else (2*a*(c-b)+c)//(2*c)
            check(f'{target} HTTP calculation {index+1}',
                  lambda target=target,row=row,keys=keys:json.loads(request('/api/'+target,dict(zip(keys,row)))),
                  lambda data,expected=expected,result_key=result_key:type(data.get(result_key)) is int and data[result_key]==expected)
    for name,path,field in (('Connected timeline','/api/timeline','stages'),
                            ('Counterexample evidence','/api/rejection-demo','rows')):
        check(name,lambda path=path:json.loads(request(path)),
              lambda data,field=field:data.get('schema_version')==1 and isinstance(data.get(field),list) and bool(data[field]))
    return {'schema_version':1,'checked_at':datetime.now(timezone.utc).isoformat(),'origin':origin,
            'passed':all(row['passed'] for row in checks),'checks':checks,
            'scope':'Fresh read-only HTTP checks of the published visitor demo. No Duo execution, GitLab changes or deployment is performed.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('origin');parser.add_argument('--authenticated',action='store_true')
    parser.add_argument('--output',default='artifacts/public-demo-check.json')
    args=parser.parse_args()
    try:report=verify_demo(args.origin,developer_identity() if args.authenticated else None)
    except (OSError,ValueError,RuntimeError) as exc:report={'passed':False,'error':type(exc).__name__}
    path=Path(args.output);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
    raise SystemExit(0 if report['passed'] else 1)
