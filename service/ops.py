"""Inspect a durable service database or retry due status deliveries.

No verification, agent invocation, merge or deployment is performed here.
"""
import argparse
from contextlib import closing
import json
from pathlib import Path
from service.github import GitHub
from service.policy import load
from service.store import open_store
from service.worker import publish_pending


def inspect(store, job=None):
    if job is None:return store.metrics()
    result=store.get(job)
    result['status_publication']=store.publication_status(job)
    return result


def drain(store, policies, github, limit=10):
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError('Delivery batch must be between 1 and 100')
    # Do not accidentally publish decisions using a different trusted source
    # version. Start the matching API to register reviewed policy changes.
    for name,project in policies.items():
        if store.project(name)['policy']!=project['policy']:
            raise ValueError('Policy mismatch; use the matching trusted service version')
    # This command is for a single owner's database, not per-tenant credentials.
    with closing(store.connect()) as db:
        registered={r['id'] for r in db.execute('SELECT id FROM projects')}
    if registered!=set(policies):
        raise ValueError('Policy must cover every project in this database')
    attempted=0
    while attempted<limit and publish_pending(store,github):attempted+=1
    return {'attempted_publications':attempted,**store.metrics(),
            'scope':'Due status deliveries only; retry backoff is preserved.'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--db',default='artifacts/service.sqlite3')
    commands=parser.add_subparsers(dest='action',required=True)
    commands.add_parser('summary')
    view=commands.add_parser('inspect');view.add_argument('--job',required=True)
    retry=commands.add_parser('drain')
    retry.add_argument('--policy',required=True)
    retry.add_argument('--limit',type=int,default=10)
    args=parser.parse_args()
    if not Path(args.db).is_file():parser.error('Database does not exist; refusing to create an empty one')
    store=open_store(args.db)
    try:
        if args.action=='drain':
            result=drain(store,load(args.policy),GitHub(),args.limit)
        else:result=inspect(store,args.job if args.action=='inspect' else None)
    except (ValueError,KeyError):parser.error('Unknown job/project or incompatible trusted policy')
    print(json.dumps(result,indent=2))
    return 2 if args.action=='drain' and result['pending_status_publications'] else 0


if __name__=='__main__':raise SystemExit(main())
