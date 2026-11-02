CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL,
    order_key TEXT NOT NULL,
    amount_cents INTEGER NOT NULL,
    UNIQUE (account_id, order_key)
);
CREATE TABLE deliveries (
    account_id TEXT NOT NULL,
    event_id TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    order_id INTEGER NOT NULL,
    PRIMARY KEY (account_id, event_id)
);
