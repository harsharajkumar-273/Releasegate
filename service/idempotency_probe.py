"""Trusted probe body, executed inside the explicitly selected experiment sandbox.

The adapter contract is handler.py:process_delivery(db, event, fail_after_order=False)
and schema.sql with orders/deliveries tables. It is not a universal webhook runner.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from threading import Barrier, Lock, local


def main():
    root=Path(sys.argv[1])
    spec=importlib.util.spec_from_file_location('experiment_candidate',root/'handler.py')
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    handler=module.process_delivery
    original_connect=sqlite3.connect
    trace=[];lock=Lock();thread_context=local();trace_limit=220
    def traced_connect(*args,**kwargs):
        connection=original_connect(*args,**kwargs)
        account=getattr(thread_context,'account',None);event_id=getattr(thread_context,'event',None)
        scenario=getattr(thread_context,'scenario',None)
        def record(sql):
            with lock:
                if len(trace)<trace_limit:
                    trace.append({'scenario':scenario,'account_id':account,'event_id':event_id,'sql':sql[:1000]})
        connection.set_trace_callback(record)
        return connection
    sqlite3.connect=traced_connect
    cases=[]
    def run_case(name, deliveries, expected_orders, expected_deliveries, errors=None, parallel=False, crash=False, retry=False, bypass=False):
        with tempfile.TemporaryDirectory(prefix='webhook-case-') as directory:
            database=str(Path(directory)/'orders.db')
            with closing(original_connect(database)) as connection:
                connection.executescript((root/'schema.sql').read_text())
                constraints={}
                for table in ('orders','deliveries'):
                    columns=[]
                    for index in connection.execute('PRAGMA index_list('+table+')').fetchall():
                        if index[2]:
                            # Generated SQLite index names are read from SQLite,
                            # quoted as identifiers rather than evaluated SQL.
                            quoted='"'+index[1].replace('"','""')+'"'
                            columns.append([row[2] for row in connection.execute('PRAGMA index_info('+quoted+')')])
                    constraints[table]=columns
            barrier=Barrier(len(deliveries)) if parallel else None
            def invoke(event, fail=False):
                thread_context.account=event['account_id'];thread_context.event=event['event_id'];thread_context.scenario=name
                if barrier is not None:barrier.wait(timeout=10)
                try:
                    value=handler(database,dict(event),fail_after_order=fail)
                    return {'result':'ok','order_id':value}
                except Exception as exc:
                    # Exception messages are candidate-controlled. Store only a
                    # short value as observation, never use it as an instruction.
                    return {'result':type(exc).__name__,'detail':str(exc)[:100]}
            if parallel:
                with ThreadPoolExecutor(len(deliveries)) as pool:
                    outcomes=list(pool.map(invoke,deliveries))
            else:
                outcomes=[invoke(event,crash and index==0) for index,event in enumerate(deliveries)]
            database_rejected_duplicate=None
            if bypass:
                event=deliveries[0]
                with closing(original_connect(database,isolation_level=None)) as connection:
                    try:
                        connection.execute('INSERT INTO orders(account_id,order_key,amount_cents) VALUES (?,?,?)',
                                           (event['account_id'],event['order_key'],event['amount_cents']))
                        database_rejected_duplicate=False
                    except sqlite3.IntegrityError:database_rejected_duplicate=True
            with closing(original_connect(database)) as connection:
                orders=connection.execute('SELECT account_id,order_key,amount_cents FROM orders ORDER BY account_id,order_key,amount_cents').fetchall()
                ledger=connection.execute('SELECT account_id,event_id,order_id FROM deliveries ORDER BY account_id,event_id').fetchall()
                orphan_count=connection.execute('SELECT count(*) FROM orders o WHERE NOT EXISTS (SELECT 1 FROM deliveries d WHERE d.order_id=o.id)').fetchone()[0]
            expected_errors=errors or ['ok']*len(deliveries)
            passed=(len(orders)==expected_orders and len(ledger)==expected_deliveries and
                    [o['result'] for o in outcomes]==expected_errors and orphan_count==0)
            stored_ids={(row[0],row[1]):row[2] for row in ledger}
            for event,outcome in zip(deliveries,outcomes):
                if outcome['result']=='ok':
                    passed=passed and type(outcome.get('order_id')) is int and outcome['order_id']==stored_ids.get((event['account_id'],event['event_id']))
            if bypass:passed=passed and database_rejected_duplicate is True
            # For retry-after-crash, first observe durable state before retrying.
            before_retry={'orders':len(orders),'deliveries':len(ledger),'orphans':orphan_count}
            if retry:
                outcome=invoke(deliveries[0]);outcomes.append(outcome)
                with closing(original_connect(database)) as connection:
                    retry_rows=connection.execute('SELECT account_id,order_key,amount_cents FROM orders').fetchall()
                    retry_id=connection.execute('SELECT order_id FROM deliveries').fetchone()
                    after_retry_orders=len(retry_rows)
                    after_retry_deliveries=connection.execute('SELECT count(*) FROM deliveries').fetchone()[0]
                expected_row=(deliveries[0]['account_id'],deliveries[0]['order_key'],deliveries[0]['amount_cents'])
                passed=(passed and outcome['result']=='ok' and retry_rows==[expected_row] and after_retry_deliveries==1
                        and type(outcome.get('order_id')) is int and retry_id is not None and outcome['order_id']==retry_id[0])
            else:after_retry_orders=after_retry_deliveries=None
            # Check actual row contents as well as counts; returning an ID or
            # hardcoding "one row" cannot substitute for persisting real inputs.
            allowed={(event['account_id'],event['order_key'],event['amount_cents']) for event in deliveries}
            passed=passed and all(tuple(row) in allowed for row in orders)
            cases.append({'name':name,'passed':passed,'delivery_attempts':len(outcomes),
                'event_ids':[event['event_id'] for event in deliveries],
                'accounts':[event['account_id'] for event in deliveries],
                'expected_orders':expected_orders,'expected_deliveries':expected_deliveries,
                'observed':before_retry,'after_retry_orders':after_retry_orders,
                'after_retry_deliveries':after_retry_deliveries,'outcomes':outcomes,
                'database_rejected_duplicate':database_rejected_duplicate,
                'database_unique_indexes':constraints})
    try:
        inputs=EXPERIMENT_INPUT
        suffix=inputs['nonce']
        event={'account_id':'account-A','event_id':'event-'+suffix,'order_key':'order-'+suffix,
               'amount_cents':inputs['amount_cents']}
        run_case('duplicate_delivery',[event,event],1,1)
        run_case('lost_response_retry',[event,event],1,1)
        run_case('concurrent_duplicate_delivery',[event]*6,1,1,parallel=True)
        run_case('same_order_different_event',[event,{**event,'event_id':'other-'+suffix}],1,2)
        run_case('payload_conflict',[event,{**event,'amount_cents':event['amount_cents']+1}],1,1,['ok','ValueError'])
        run_case('business_order_conflict',[event,{**event,'event_id':'conflict-'+suffix,'amount_cents':event['amount_cents']+1}],1,1,['ok','ValueError'])
        run_case('crash_then_retry',[event],0,0,['RuntimeError'],crash=True,retry=True)
        run_case('account_isolation',[event,{**event,'account_id':'account-B'}],2,2)
        run_case('distinct_orders',[event,{**event,'event_id':'distinct-'+suffix,'order_key':'distinct-order-'+suffix}],2,2)
        run_case('database_business_uniqueness',[event],1,1,bypass=True)
        print(json.dumps({'schema_version':1,'adapter':'sqlite-webhook-orders-v1',
            'experiment_input':inputs,
            'passed':all(case['passed'] for case in cases),'cases':cases,'sql_trace':trace,
            'trace_truncated':len(trace)>=trace_limit,
            'scope':'Controlled database behavior experiment, not production tracing or tamper-proof malicious-code verification.'}))
    finally:sqlite3.connect=original_connect


if __name__=='__main__':main()
