"""Real local API -> durable worker -> Docker -> optional GitHub status drill.

Uses an existing private draft PR. Does not create a repair, merge, or deploy.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import tempfile
from threading import Thread
from service.api import Server
from service.client import VerificationClient, ClientError
from service.credentials import issue
from service.github import GitHub, status_context
from service.policy import load
from service.store import Store
from service.worker import run_once, publish_pending


def demonstrate(policy_path, project, number, output, codegraph_root=None, publish=False):
    policies=load(policy_path)
    if project not in policies:raise ValueError('Unknown configured project')
    github=GitHub()
    # Temporary database keeps each demonstration fresh and is copied into the
    # persistent artifact directory below, rather than reusing old green evidence.
    output=Path(output);output.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='service-drill-') as directory:
        store=Store(Path(directory)/'state.db')
        for name,row in policies.items():store.register(name,row['config'],row['policy'])
        token,secret=secrets.token_hex(32),secrets.token_hex(32)
        registry=Path(directory)/'grants.json';env_file=Path(directory)/'client.env'
        issue(registry,env_file,'drill-agent',[project],set(policies))
        client_token=env_file.read_text().strip().split('=',1)[1]
        server=Server(('127.0.0.1',0),store,policies,github,token,secret,registry)
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        client=VerificationClient(f'http://127.0.0.1:{server.server_port}',client_token)
        try:
            try:client.request('/v1/metrics')
            except ClientError as exc:
                if exc.status!=403:raise
            else:raise AssertionError('Scoped client unexpectedly has owner access')
            first=client.submit(project,number,'drill-verify')
            duplicate=client.submit(project,number,'drill-verify')
            assert duplicate['duplicate'] and first['job_id']==duplicate['job_id']
            before=client.decision(project,number)
            assert not before['merge_allowed']
            processed=run_once(store,policies,github,codegraph_root=codegraph_root,publish=publish)
            assert processed==first['job_id']
            client_result=client.wait(first['job_id'],timeout=30)
            decision=client_result.get('current_decision') or client.decision(project,number)
            job=client_result.get('job') or client.job(first['job_id'])
            if publish:
                # Drain pending status events; failed publications remain durable.
                for _ in range(3):
                    if not publish_pending(store,github):break
            job['status_publication']=store.publication_status(first['job_id'])
            result={'schema_version':1,'checked_at':datetime.now(timezone.utc).isoformat(),
                'repository':policies[project]['config']['repository'],'pull_request':number,
                'duplicate_event_created_one_job':True,'before':before,'after':decision,
                'job':job,'status_publication_requested':publish,
                'agent_client':{'outcome':client_result['outcome'],
                                'ready_for_review':client_result['ready_for_review'],
                                'scope_projects':[project],'owner_metrics_denied':True},
                'required_status_context':status_context(policies[project]['policy']),
                'scope':'Operator-submitted local HTTP request against a real GitHub PR, followed by the real Docker verifier. Not a GitHub-delivered webhook, new agent execution, merge, deployment, or enforced branch protection.'}
            output.write_text(json.dumps(result,indent=2))
            # Preserve durable queue/audit data for inspection after the server stops.
            import sqlite3
            with sqlite3.connect(store.path) as source, sqlite3.connect(str(output.with_suffix('.sqlite3'))) as dest:
                source.backup(dest)
            output.with_suffix('.sqlite3').chmod(0o600)
            return result
        finally:
            server.shutdown();server.server_close();thread.join()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',required=True)
    parser.add_argument('--project',required=True)
    parser.add_argument('--pull',required=True,type=int)
    parser.add_argument('--output',default='artifacts/service-drill.json')
    parser.add_argument('--codegraph-root')
    parser.add_argument('--publish-status',action='store_true')
    args=parser.parse_args()
    result=demonstrate(args.policy,args.project,args.pull,args.output,args.codegraph_root,args.publish_status)
    print(json.dumps({'status':result['job']['status'],'head_sha':result['job']['head'],
        'duplicate_reused_job':result['duplicate_event_created_one_job'],
        'status_publication':result['job']['status_publication'],
        'merge_allowed_by_service':result['after']['merge_allowed'],'output':args.output},indent=2))
    raise SystemExit(0 if result['job']['status'] in ('passed','rejected','needs_verification') else 1)
