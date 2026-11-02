"""Explicit differential experiment for an owner-selected SQLite webhook adapter."""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tempfile
import shutil
import secrets
from scripts.validate_repair import inventory, run, IGNORE
from service.crosslayer import extract

ROOT=Path(__file__).resolve().parents[1]
FIXTURES=ROOT/'examples/webhook-orders'


def fingerprint(files):
    return hashlib.sha256(json.dumps(files,sort_keys=True).encode()).hexdigest()


def probe(source,backend,inputs=None):
    source=Path(source).resolve()
    if backend not in ('docker','local'):raise ValueError('Unsupported execution backend')
    if backend=='local' and source not in (FIXTURES/'broken',FIXTURES/'repaired'):
        raise ValueError('Local execution is restricted to the controlled worked-example fixtures')
    source_files=inventory(source)
    if set(source_files)!={'handler.py','schema.sql'}:
        raise ValueError('This adapter requires a standalone directory containing only handler.py and schema.sql')
    if len(source_files)>100 or sum((source/name).stat().st_size for name in source_files)>1_000_000:
        raise ValueError('Adapter source exceeds budget')
    identity=fingerprint(source_files)
    with tempfile.TemporaryDirectory(prefix='webhook-experiment-') as directory:
        snapshot=Path(directory)/'source'
        shutil.copytree(source,snapshot,ignore=shutil.ignore_patterns(*IGNORE))
        before=inventory(snapshot)
        if before!=source_files:raise ValueError('Source changed while the experiment snapshot was copied')
        graph=extract(snapshot,identity)
        inputs=inputs or {'nonce':secrets.token_hex(8),'amount_cents':1000+secrets.randbelow(9000)}
        code='EXPERIMENT_INPUT = '+repr(inputs)+'\n'+(ROOT/'service/idempotency_probe.py').read_text()
        result=run(snapshot,code,backend=backend,timeout=45,limit=180000)
        unchanged=inventory(snapshot)==before
    if result['exit_code']!=0:
        return {'status':'infrastructure_unavailable' if result['exit_code'] in (124,125) else 'experiment_unavailable',
                'source_fingerprint':identity,'source_unchanged':unchanged,'exit_code':result['exit_code'],
                'can_authorize_repair':False,'graph':graph}
    try:
        observations=json.loads(result['stdout'])
        if (observations.get('adapter')!='sqlite-webhook-orders-v1' or len(observations['cases'])!=10
                or observations.get('experiment_input')!=inputs
                or type(observations.get('passed')) is not bool
                or any(type(case.get('passed')) is not bool for case in observations['cases'])
                or observations['passed']!=all(case['passed'] for case in observations['cases'])):
            raise ValueError('Invalid experiment observation')
    except (ValueError,KeyError,TypeError,AttributeError):raise ValueError('Experiment output is missing or malformed') from None
    return {'status':'observed','source_fingerprint':identity,'source_unchanged':unchanged,
            'exit_code':0,'graph':graph,'observations':observations,'can_authorize_repair':False}


def investigate(before,after,backend='docker'):
    inputs={'nonce':secrets.token_hex(8),'amount_cents':1000+secrets.randbelow(9000)}
    baseline=probe(before,backend,inputs);candidate=probe(after,backend,inputs)
    hypotheses=[]
    probes={'delivery_deduplication':['duplicate_delivery','lost_response_retry','concurrent_duplicate_delivery'],
            'business_order_identity':['same_order_different_event','business_order_conflict'],
            'atomic_order_and_delivery_transaction':['crash_then_retry'],
            'database_business_uniqueness':['database_business_uniqueness'],
            'payload_binding':['payload_conflict']}
    available=baseline['status']==candidate['status']=='observed'
    if available:
        left={c['name']:c for c in baseline['observations']['cases']}
        right={c['name']:c for c in candidate['observations']['cases']}
        for name,cases in probes.items():
            reproduced=any(not left[c]['passed'] for c in cases)
            resolved=all(right[c]['passed'] for c in cases)
            hypotheses.append({'id':name,'supporting_cases':cases,
                'baseline_failure_observed':reproduced,'candidate_cases_passed':resolved,
                'status':'supported_in_controlled_experiment' if reproduced and resolved else
                         'still_failing' if not resolved else 'not_reproduced',
                'disproof_condition':'The baseline satisfies these invariants, or the candidate still violates them.'})
    comparison=(available and baseline['source_unchanged'] and candidate['source_unchanged'] and
                not baseline['observations']['passed'] and candidate['observations']['passed'])
    return {'schema_version':1,'checked_at':datetime.now(timezone.utc).isoformat(),
        'engine':{name:hashlib.sha256((ROOT/path).read_bytes()).hexdigest() for name,path in
                  [('probe_sha256','service/idempotency_probe.py'),('crosslayer_sha256','service/crosslayer.py'),
                   ('runner_sha256','scripts/validate_repair.py')]},
        'backend':backend,'status':'differential_experiment_complete' if available else 'experiment_unavailable',
        'baseline':baseline,'candidate':candidate,'hypotheses':hypotheses,
        'evidence_chains':{'baseline':evidence_chains(baseline),'candidate':evidence_chains(candidate)},
        'fail_before_pass_after':comparison,'can_authorize_repair':False,'ready_for_review':False,
        'causal_limits':'The controlled repair changes both handler and schema. These probes test invariants; they do not isolate a single change as the universal cause of a production incident.',
        'scope':'Owner-selected controlled webhook/SQLite experiment. No live HTTP provider, production trace, agent repair, merge or deployment. Passing does not authorize a generic repository.'}


def evidence_chains(stage):
    if stage['status']!='observed':return []
    graph=stage['graph'];observations=stage['observations']
    nodes={node['id']:node for node in graph['nodes']}
    route_edges=[edge for edge in graph['edges'] if edge['kind']=='declares_handler'
                 and nodes.get(edge['to'],{}).get('label')=='process_delivery']
    chain=[]
    for case in observations['cases']:
        sql=[row['sql'] for row in observations['sql_trace'] if row['scenario']==case['name']]
        chain.append({'scenario':case['name'],'source_fingerprint':stage['source_fingerprint'],
            'route_handler_links':[{'route':edge['from'],'handler':edge['to'],
                                   'confidence':edge['confidence']} for edge in route_edges],
            'transaction_source_nodes':[node['id'] for node in graph['nodes'] if node['kind']=='transaction_statement'],
            'transaction_statements_observed':[statement for statement in sql
                                               if statement.strip().upper().startswith(('BEGIN','COMMIT','ROLLBACK'))],
            'constraint_source_nodes':[node['id'] for node in graph['nodes'] if node['kind']=='unique_constraint'],
            'database_unique_indexes_observed':case['database_unique_indexes'],
            'delivery_attempts_observed':case['delivery_attempts'],'event_ids':case['event_ids'],
            'database_state_observed':case['observed'],'case_passed':case['passed'],
            'limits':'Source links are static observations. SQL trace and database state are observations from this controlled adapter, not production telemetry or universal causal proof.'})
    return chain


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--before',default=str(FIXTURES/'broken'))
    parser.add_argument('--after',default=str(FIXTURES/'repaired'))
    parser.add_argument('--backend',choices=['docker','local'],default='docker')
    parser.add_argument('--output',default='artifacts/webhook-idempotency.json')
    args=parser.parse_args();output=Path(args.output);output.parent.mkdir(parents=True,exist_ok=True)
    output.write_text(json.dumps({'status':'unavailable','can_authorize_repair':False}))
    try:report=investigate(args.before,args.after,args.backend)
    except (ValueError,OSError):
        print(json.dumps({'status':'unavailable','can_authorize_repair':False}));return 1
    output.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps({'status':report['status'],'backend':report['backend'],
        'fail_before_pass_after':report['fail_before_pass_after'],'can_authorize_repair':False,
        'output':str(output)},indent=2))
    return 0 if report['fail_before_pass_after'] else 1


if __name__=='__main__':raise SystemExit(main())
