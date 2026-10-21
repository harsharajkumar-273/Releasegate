"""Operator-only real rollback drill on a NEW PRIVATE synthetic service.

Never targets the public demo service or runs inside the Duo repair environment.
Default is a read-only plan. --apply explicitly builds images and routes traffic
on the private drill service. Cloud charges apply. No IAM grants or merges.
"""
import argparse
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.cloud_release import traffic_spec
from scripts.verify_live import verify_http,developer_identity

ROOT=Path(__file__).resolve().parents[1]
PUBLIC_SERVICE='checkout-release-recovery'
PROJECT='gitlab-511604'
REGION='us-central1'


def execute(args):
    result=subprocess.run(['gcloud',*args,'--format=json','--quiet'],cwd=ROOT,capture_output=True,text=True,timeout=1200)
    if result.returncode:
        # Avoid emitting arbitrary upstream text or identity data in evidence.
        raise RuntimeError('Cloud operation failed: '+args[0]+' '+args[1])
    return json.loads(result.stdout) if result.stdout.strip() else {}


def save(path,report):
    path=Path(path)
    path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(report,indent=2))
    temp.replace(path)


def drill(service,source_sha,run=execute,verify=None,identity=developer_identity,output='artifacts/cloud-rollback-drill.json'):
    if not re.fullmatch(r'checkout-recovery-drill-[a-z0-9-]{1,30}',service) or service==PUBLIC_SERVICE:
        raise ValueError('Only a dedicated checkout-recovery-drill-* service is permitted')
    if not re.fullmatch('[0-9a-f]{40}',source_sha): raise ValueError('Full source SHA required')
    common=['--project',PROJECT,'--region',REGION]
    report={'schema_version':1,'mode':'cloud-drill','project':PROJECT,'region':REGION,
            'service':service,'source_sha':source_sha,'event_id':uuid4().hex,
            'created_at':datetime.now(timezone.utc).isoformat(),'status':'preparing',
            'public_service_modified':False,'events':[]}
    stable_revision=None
    fault_revision=None
    fault_active=False
    def event(kind,**data):
        report['events'].append({'kind':kind,'at':datetime.now(timezone.utc).isoformat(),**data})
        save(output,report)
    def describe():return run(['run','services','describe',service,*common])
    def verify_url(url):
        if verify is not None:return verify(url)
        return verify_http(url,identity())
    # Refuse to modify any existing service, including a previous drill.
    existing=run(['run','services','list',*common])
    if any(row.get('metadata',{}).get('name')==service for row in existing):
        raise ValueError('Drill service already exists; choose a new drill ID')
    try:
        prefix=f'{REGION}-docker.pkg.dev/{PROJECT}/checkout-recovery/checkout'
        stable_tag=f'{prefix}:{source_sha}-drill-stable'
        fault_tag=f'{prefix}:{source_sha}-drill-fault'
        event('build_requested')
        print('Building stable and deliberately defective drill images...',flush=True)
        build=run(['builds','submit','--project',PROJECT,'--config','deployment/drill-cloudbuild.yaml',
                   '--substitutions',f'_STABLE_IMAGE={stable_tag},_FAULT_IMAGE={fault_tag}','--suppress-logs','.'])
        images={row['name']:row['digest'] for row in build.get('results',{}).get('images',[])}
        def immutable(tag):
            digest=images.get(tag,'')
            if not re.fullmatch('sha256:[0-9a-f]{64}',digest):raise ValueError('Build did not return immutable image digests')
            return prefix+'@'+digest
        report['build_id']=build['id']
        report['stable_image']=immutable(stable_tag)
        report['fault_image']=immutable(fault_tag)
        if report['stable_image']==report['fault_image']:raise ValueError('Drill images unexpectedly identical')
        run(['run','deploy',service,'--image',report['stable_image'],'--no-allow-unauthenticated',
             '--max-instances=1','--min-instances=0','--concurrency=4',*common])
        stable=describe()
        stable_spec=traffic_spec(stable)
        stable_revision=stable['status']['latestReadyRevisionName']
        if stable_spec!=stable_revision+'=100':raise ValueError('Unexpected initial drill routing')
        report['url']=stable['status']['url']
        report['stable_revision']=stable_revision
        report['baseline']=verify_url(report['url'])
        if report['baseline'].get('passed') is not True:raise ValueError('Initial stable checkout did not pass')
        event('baseline_verified',revision=stable_revision)
        run(['run','deploy',service,'--image',report['fault_image'],'--no-traffic','--tag','fault',*common])
        candidate=describe()
        if traffic_spec(candidate)!=stable_spec:raise ValueError('Stable routing changed before drill')
        fault_revision=candidate['status']['latestReadyRevisionName']
        if fault_revision==stable_revision:raise ValueError('No distinct faulty revision')
        report['fault_revision']=fault_revision
        # The operator deliberately serves the defect ONLY on the private drill.
        # Mark uncertain routing before invoking the write, so failed responses
        # still lead to a routing read and restoration attempt in finally.
        fault_active=True
        run(['run','services','update-traffic',service,'--to-revisions',fault_revision+'=100',*common])
        if traffic_spec(describe())!=fault_revision+'=100':raise ValueError('Fault traffic was not established')
        event('fault_served',revision=fault_revision)
        report['failure']=verify_url(report['url'])
        # Require the known semantic pricing failure, not a transport failure.
        observed=report['failure'].get('results',[])
        reproduced=any(row.get('subtotal_cents')==10000 and row.get('discount_percent')==20
                       and row.get('tax_percent')==10 and type(row.get('actual_cents')) is int
                       and row['actual_cents']==9000 and row.get('expected_cents')==8800
                       and row.get('passed') is False for row in observed)
        if not reproduced:raise ValueError('Known business failure was not observed on real HTTP')
        event('business_failure_observed',actual_cents=9000,expected_cents=8800)
        report['status']='failure_observed'
    except (OSError,ValueError,KeyError,TypeError,RuntimeError,subprocess.TimeoutExpired) as exc:
        report['status']='drill_failed'
        report['error']=type(exc).__name__
    finally:
        if fault_active and stable_revision and fault_revision:
            try:
                current=traffic_spec(describe())
                if current==fault_revision+'=100':
                    run(['run','services','update-traffic',service,'--to-revisions',stable_revision+'=100',*common])
                elif current!=stable_revision+'=100':
                    raise RuntimeError('Routing changed by another operator')
                if traffic_spec(describe())!=stable_revision+'=100':raise RuntimeError('Restoration unconfirmed')
                report['recovery']=verify_url(report['url'])
                if report['recovery'].get('passed') is not True:raise RuntimeError('Recovered checkout did not pass')
                report['stable_restored']=True
                event('stable_restored',revision=stable_revision)
                if report['status']=='failure_observed':report['status']='rollback_verified'
            except (OSError,ValueError,KeyError,TypeError,RuntimeError,subprocess.TimeoutExpired) as exc:
                report['status']='manual_recovery_required'
                report['recovery_error']=type(exc).__name__
        report['cleanup']='Private drill service retained at stable; scales to zero. Images remain in Artifact Registry.'
        save(output,report)
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--output',default='artifacts/cloud-rollback-drill.json')
    args=parser.parse_args()
    if not args.apply:
        print(json.dumps({'read_only':True,'project':PROJECT,'target':'new private checkout-recovery-drill-* service',
                          'public_service_modified':False,'next':'Run with --apply to build and execute the operator-authorized drill.'},indent=2))
        raise SystemExit(0)
    if subprocess.run(['git','diff','--quiet','HEAD','--'],cwd=ROOT).returncode:
        raise SystemExit('Commit or discard tracked source changes before the drill')
    if subprocess.check_output(['git','ls-files','--others','--exclude-standard'],cwd=ROOT,text=True).strip():
        raise SystemExit('Use a clean reviewed checkout')
    sha=subprocess.check_output(['git','rev-parse','HEAD'],cwd=ROOT,text=True).strip()
    service='checkout-recovery-drill-'+uuid4().hex[:10]
    try:
        result=drill(service,sha,output=args.output)
    except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
        result={'status':'drill_failed','error':type(exc).__name__}
        save(args.output,result)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['status']=='rollback_verified' else 1)
