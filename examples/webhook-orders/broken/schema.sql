CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL,
    order_key TEXT NOT NULL,
    amount_cents INTEGER NOT NULL
);
CREATE TABLE deliveries (
    account_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    order_id INTEGER NOT NULL
);
