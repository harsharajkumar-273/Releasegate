"""Read-only Cloud Shell checks; does not enable APIs, billing, or deploy."""
import argparse
import json
import re
import subprocess
import shutil


def preflight(project,execute=None):
    if not re.fullmatch('[a-z][a-z0-9-]{4,61}[a-z0-9]',project):
        raise ValueError('Invalid Google Cloud project ID')
    def command(args):
        result=subprocess.run(['gcloud',*args,'--format=json'],capture_output=True,text=True,timeout=30)
        if result.returncode: raise RuntimeError('Cloud command failed; check sign-in and project permissions')
        return json.loads(result.stdout)
    if execute is None and shutil.which('gcloud') is None:
        return {'project':project,'read_only':True,'ready':False,'checks':{},'blocker':'gcloud CLI unavailable; run this check in Google Cloud Shell'}
    execute=execute or command
    report={'project':project,'read_only':True,'ready':False,'checks':{}}
    for name,args in [('project',['projects','describe',project]),('billing',['billing','projects','describe',project]),('apis',['services','list','--enabled','--project',project])]:
        try:
            value=execute(args)
            if name=='billing': report['checks'][name]=value.get('billingEnabled') is True
            elif name=='project': report['checks'][name]=value.get('lifecycleState')=='ACTIVE'
            else:
                enabled={row.get('config',{}).get('name') for row in value}
                report['checks'][name]=all(api in enabled for api in ['run.googleapis.com','cloudbuild.googleapis.com','artifactregistry.googleapis.com'])
        except (OSError,ValueError,RuntimeError,subprocess.TimeoutExpired):
            report['checks'][name]=False
    report['ready']=all(report['checks'].values())
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project',default='gitlab-511604')
    args=parser.parse_args()
    result=preflight(args.project)
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result['ready'] else 1)
