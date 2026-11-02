"""Controlled repaired fixture: atomically deduplicate deliveries and business orders."""
import hashlib
import json
import sqlite3


def process_delivery(database, event, fail_after_order=False):
    payload = json.dumps({k: event[k] for k in ('order_key', 'amount_cents')}, sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    connection = sqlite3.connect(database, isolation_level=None, timeout=10)
    try:
        connection.execute('BEGIN IMMEDIATE')
        prior = connection.execute(
            'SELECT payload_digest, order_id FROM deliveries WHERE account_id=? AND event_id=?',
            (event['account_id'], event['event_id'])).fetchone()
        if prior:
            if prior[0] != digest:
                raise ValueError('delivery_conflict')
            connection.execute('COMMIT')
            return prior[1]
        order = connection.execute(
            'SELECT id, amount_cents FROM orders WHERE account_id=? AND order_key=?',
            (event['account_id'], event['order_key'])).fetchone()
        if order and order[1] != event['amount_cents']:
            raise ValueError('order_conflict')
        if not order:
            inserted = connection.execute(
                'INSERT INTO orders(account_id, order_key, amount_cents) VALUES (?, ?, ?)',
                (event['account_id'], event['order_key'], event['amount_cents']))
            order_id = inserted.lastrowid
        else:
            order_id = order[0]
        if fail_after_order:
            raise RuntimeError('injected_failure')
        connection.execute(
            'INSERT INTO deliveries(account_id, event_id, payload_digest, order_id) VALUES (?, ?, ?, ?)',
            (event['account_id'], event['event_id'], digest, order_id))
        connection.execute('COMMIT')
        return order_id
    except BaseException:
        if connection.in_transaction:
            connection.execute('ROLLBACK')
        raise
    finally:
        connection.close()


ROUTES = {'/webhooks/order-paid': process_delivery}
