"""Controlled faulty fixture: every retry creates another order in autocommit."""
import hashlib
import json
import sqlite3


def process_delivery(database, event, fail_after_order=False):
    payload = json.dumps({k: event[k] for k in ('order_key', 'amount_cents')}, sort_keys=True)
    digest = hashlib.sha256(payload.encode()).hexdigest()
    connection = sqlite3.connect(database, isolation_level=None, timeout=10)
    try:
        order = connection.execute(
            'INSERT INTO orders(account_id, order_key, amount_cents) VALUES (?, ?, ?)',
            (event['account_id'], event['order_key'], event['amount_cents']))
        if fail_after_order:
            raise RuntimeError('injected_failure')
        connection.execute(
            'INSERT INTO deliveries(account_id, event_id, payload_digest, order_id) VALUES (?, ?, ?, ?)',
            (event['account_id'], event['event_id'], digest, order.lastrowid))
        return order.lastrowid
    finally:
        connection.close()


ROUTES = {'/webhooks/order-paid': process_delivery}
