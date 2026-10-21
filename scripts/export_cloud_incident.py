"""Read-only export of manually captured Cloud Run drill evidence.

Reads saved HTTP observations and current named routing. Does not claim that
local JSON files are cryptographic attestations or that the drill was automatic.
"""
import argparse
import json
import re
import sys
from datetime import datetime,timezone
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.cloud_rollback_drill import execute,save,PROJECT,REGION
from scripts.cloud_release import traffic_spec
from app.verifier import CASES


def validate_observations(data,recovered=False):
    rows=data.get('results',[])
    expected={(case['subtotal_cents'],case['discount_percent'],case['tax_percent']):case['expected_cents'] for case in CASES}
    if len(rows)!=len(expected):raise ValueError('All three HTTP observations are required')
    seen=set()
    for row in rows:
        values=tuple(row.get(key) for key in ('subtotal_cents','discount_percent','tax_percent'))
        if values not in expected or values in seen:raise ValueError('Unexpected or duplicate checkout observation')
        seen.add(values)
        if type(row.get('actual_cents'))is not int or row.get('expected_cents')!=expected[values]:
            raise ValueError('Missing numeric HTTP result or altered contract')
        correct=row['actual_cents']==expected[values]
        if row.get('passed') is not correct:raise ValueError('Result flags disagree with observed amounts')
        if recovered and not correct:raise ValueError('Recovery did not pass every contract')
    if data.get('passed') is not all(row['passed'] for row in rows):raise ValueError('Overall flag contradicts results')
    if not recovered and not any(row['actual_cents']==9000 and row['expected_cents']==8800 for row in rows):
        raise ValueError('Known cloud failure is missing')


def export(service,stable_revision,fault_revision,failure,recovery,run=execute):
    if not re.fullmatch(r'checkout-recovery-drill-[a-z0-9-]{1,30}',service):raise ValueError('Only a private drill service is permitted')
    for revision in (stable_revision,fault_revision):
        if not re.fullmatch(re.escape(service)+r'-[a-z0-9-]+',revision):raise ValueError('Revision belongs to another service')
    if stable_revision==fault_revision:raise ValueError('Distinct revisions required')
    validate_observations(failure)
    validate_observations(recovery,recovered=True)
    current=run(['run','services','describe',service,'--project',PROJECT,'--region',REGION])
    if traffic_spec(current)!=stable_revision+'=100':raise ValueError('Stable does not have 100 percent of traffic')
    revisions={}
    for name in (stable_revision,fault_revision):
        data=run(['run','revisions','describe',name,'--project',PROJECT,'--region',REGION])
        image=data.get('status',{}).get('imageDigest','')
        if not re.fullmatch(r'us-central1-docker\.pkg\.dev/gitlab-511604/checkout-recovery/checkout@sha256:[0-9a-f]{64}',image):
            raise ValueError('Immutable drill image digest unavailable')
        revisions[name]=image
    if revisions[stable_revision]==revisions[fault_revision]:raise ValueError('Revisions do not use distinct images')
    return {'schema_version':1,'mode':'cloud-drill','status':'rollback_verified',
            'project':PROJECT,'region':REGION,'service':service,'event_id':uuid4().hex,
            'created_at':datetime.now(timezone.utc).isoformat(),'capture':'manual operator HTTP files plus read-only cloud routing and image metadata',
            'stable_revision':stable_revision,'fault_revision':fault_revision,
            'stable_image':revisions[stable_revision],'fault_image':revisions[fault_revision],
            'stable_restored':True,'public_service_modified':False,
            'failure':failure,'recovery':recovery,
            'scope':'Controlled synthetic drill. Failure history is operator-captured; current routing was checked independently by this export.'}


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--service',default='checkout-recovery-drill-01')
    parser.add_argument('--stable-revision',default='checkout-recovery-drill-01-00001-56d')
    parser.add_argument('--fault-revision',default='checkout-recovery-drill-01-00002-pob')
    parser.add_argument('--failure',default='artifacts/drill-fault.json')
    parser.add_argument('--recovery',default='artifacts/drill-restored.json')
    parser.add_argument('--output',default='artifacts/cloud-incident.json')
    args=parser.parse_args()
    try:
        def read(path):
            if Path(path).stat().st_size>100000:raise ValueError('Evidence file exceeds limit')
            return json.loads(Path(path).read_text())
        report=export(args.service,args.stable_revision,args.fault_revision,read(args.failure),read(args.recovery))
        save(args.output,report)
        print(json.dumps({'status':report['status'],'output':args.output,'capture':report['capture']},indent=2))
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as exc:
        print(json.dumps({'status':'blocked','error':type(exc).__name__,'message':str(exc)},indent=2))
        raise SystemExit(1)
