"""Trusted worker: fetch source, run existing Docker gate, optionally enrich with MCP."""
import argparse
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import tarfile
import tempfile
from threading import Event, Thread
import time
from urllib.error import HTTPError
from scripts.validate_repair import validate
from scripts.adversarial_verify import attack
from scripts.targets import get
from service.store import open_store
from service.policy import load
from service.github import GitHub, ProviderError, allow_cli_token


class InfrastructureError(RuntimeError):pass


def publish_pending(store, github):
    publication=store.claim_publication()
    if not publication:return False
    try:
        job=store.get(publication['job'])
        config=store.project(job['project'])['config']
        current=github.pull(config,job['number'])
        decision=store.decision(job['project'],job['number'],current['head'],current['base'],current['active'])
        published=github.publish(config,job,decision)
        store.publication_finished(publication,True,outcome='delivered' if published else 'superseded')
    except (OSError,ValueError,KeyError,subprocess.SubprocessError) as exc:
        category=('github_http_'+str(exc.code) if isinstance(exc,HTTPError) else
                  exc.category if isinstance(exc,ProviderError) else 'provider_or_storage_unavailable')
        if isinstance(exc,HTTPError):exc.close()
        store.publication_finished(publication,False,error=category)
    return True


def command(args,cwd,env=None):
    result=subprocess.run(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=90,env=env)
    if result.returncode:raise InfrastructureError('Source retrieval failed')
    return result.stdout


def materialize(repository, sha, destination, inspection=False):
    data=command(['git','archive',sha],repository)
    if len(data)>25_000_000:raise InfrastructureError('Source archive exceeds budget')
    skipped=[]
    with tarfile.open(fileobj=io.BytesIO(data)) as archive:
        count=0
        for entry in archive:
            count+=1
            if count>10000:raise InfrastructureError('Source file count exceeds budget')
            path=PurePosixPath(entry.name)
            if path.is_absolute() or '..' in path.parts or '\\' in entry.name:
                raise ValueError('Unsafe candidate path')
            if entry.isdir():continue
            if not entry.isfile() or entry.size>2_000_000:
                if inspection:
                    skipped.append(entry.name);continue
                raise ValueError('Candidate links, special or oversized files are not allowed')
            target=destination/str(path)
            target.parent.mkdir(parents=True,exist_ok=True)
            target.write_bytes(archive.extractfile(entry).read())
    return skipped


def verify(job, config, codegraph_root=None, github=None):
    inspection=config['target']=='repository'
    target=None if inspection else get(config['target'])
    with tempfile.TemporaryDirectory(prefix='verification-worker-') as directory:
        root=Path(directory)
        repo=root/'source.git';before=root/'baseline';after=root/'candidate'
        before.mkdir();after.mkdir()
        command(['git','init','--bare','--quiet',str(repo)],root)
        url='https://github.com/'+config['repository']+'.git'
        token=os.environ.get('RECOVERY_GITHUB_TOKEN')
        helper=['-c','credential.helper=!gh auth git-credential'] if token or allow_cli_token() else []
        prefix=['git','-c','core.hooksPath=/dev/null','-c','credential.helper=',*helper,'-C',str(repo)]
        # git arguments are fixed by trusted policy and validated commit identities. The fetch
        # sees only what it needs: never the API token, webhook secret or grant registry path.
        fetch_env={'PATH':os.environ.get('PATH',''),'HOME':os.environ.get('HOME',''),'GIT_TERMINAL_PROMPT':'0'}
        if token:fetch_env['GH_TOKEN']=token
        command(prefix+['fetch','--quiet','--depth=1',url,job['base'],job['head']],root,env=fetch_env)
        context={'status':'not_configured','advisory_only':True}
        context_target=config.get('context_target') if inspection else target.file+'#'+target.function
        if codegraph_root and context_target:
            from scripts.codegraph_context import build
            try:
                context=build(repo,codegraph_root,context_target,job['head'])
            except (ValueError,OSError,subprocess.SubprocessError):
                context={'status':'unavailable','advisory_only':True}
        if inspection:
            from service.repository import inspect
            skipped=materialize(repo,job['base'],before,inspection=True)
            skipped+=materialize(repo,job['head'],after,inspection=True)
            ci=(github or GitHub()).evidence(config['repository'],job['head'])
            diagnosis=inspect(before,after,job,ci,context,skipped)
            return {'head_sha':job['head'],'base_sha':job['base'],'policy':job['policy'],
                'validation':{'passed':False,'status':'needs_verification','backend':'not_executed',
                              'reason':'Repository investigation requires an independent execution adapter.'},
                'reasoning':context,'investigation':diagnosis}
        materialize(repo,job['base'],before)
        materialize(repo,job['head'],after)
        try:
            report=validate(before,after,backend='docker',target=target)
        except RuntimeError:
            # Trusted reference execution may fail before validate can return a
            # stage report. Candidate exceptions are captured inside containers.
            raise InfrastructureError('Trusted reference execution unavailable') from None
        for stage in ('before','after','existing_tests','contracts'):
            if report.get(stage,{}).get('exit_code')==125:
                raise InfrastructureError('Container runtime unavailable')
        if report.get('passed'):
            try:
                report['adversarial']=attack(after,backend='docker',target=target)
            except RuntimeError:
                raise InfrastructureError('Trusted adversarial execution unavailable') from None
            if any(row.get('exit_code')==125 for row in report['adversarial'].get('attacks',[])):
                raise InfrastructureError('Adversarial execution unavailable')
            report['passed']=report['adversarial']['passed'] is True
        return {'head_sha':job['head'],'base_sha':job['base'],'policy':job['policy'],
                'validation':report,'reasoning':context}


def run_once(store, policies, github, execute=verify, codegraph_root=None, publish=False, lease=120):
    job=store.claim(lease=lease,policies={name:row['policy'] for name,row in policies.items()})
    if not job:
        if publish:publish_pending(store,github)
        return None
    stop=Event()
    def renew():
        while not stop.wait(max(0.1,lease/3)):
            if not store.heartbeat(job['id'],job['token'],lease):return
    thread=Thread(target=renew,daemon=True);thread.start()
    try:
        project=store.project(job['project'])
        if project['policy']!=policies[job['project']]['policy']:
            raise InfrastructureError('Worker policy is stale')
        config=project['config']
        current=github.pull(config,job['number'])
        if current['head']!=job['head'] or current['base']!=job['base'] or not current['active']:
            store.cancel(job['id']);return job['id']
        if publish:
            publish_pending(store,github)
        try:
            report=(execute(job,config,codegraph_root,github=github) if execute is verify
                    else execute(job,config,codegraph_root))
            status=('needs_verification' if config['target']=='repository' else
                    'passed' if report['validation'].get('passed') is True else 'rejected')
        except ValueError as exc:
            report={'head_sha':job['head'],'base_sha':job['base'],'policy':job['policy'],
                    'validation':{'passed':False,'reason':str(exc)[:200]}}
            status='rejected'
        current=github.pull(config,job['number'])
        if current['head']!=job['head'] or current['base']!=job['base'] or not current['active']:
            store.cancel(job['id']);return job['id']
        store.finish(job['id'],job['token'],status,report)
        if publish:
            publish_pending(store,github)
    except (InfrastructureError,OSError,subprocess.SubprocessError,KeyError,ValueError):
        store.finish(job['id'],job['token'],'infrastructure_failed',error='Source, provider or execution infrastructure unavailable')
    finally:
        stop.set();thread.join(timeout=2)
    return job['id']


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--policy',required=True)
    parser.add_argument('--db',default='artifacts/service.sqlite3')
    parser.add_argument('--codegraph-root')
    parser.add_argument('--watch',action='store_true')
    parser.add_argument('--publish-status',action='store_true')
    args=parser.parse_args()
    policies=load(args.policy);store=open_store(args.db)
    for project,p in policies.items():
        if store.project(project)['policy']!=p['policy']:
            raise ValueError('Worker policy does not match API registration; refusing to overwrite it')
    github=GitHub()
    while True:
        job=run_once(store,policies,github,codegraph_root=args.codegraph_root,publish=args.publish_status)
        print(json.dumps({'processed_job':job}),flush=True)
        if not args.watch:break
        if not job:time.sleep(2)
