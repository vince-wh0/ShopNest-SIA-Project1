CREATE TABLE IF NOT EXISTS inventory (
    sku TEXT PRIMARY KEY,
    unit_centavos INTEGER NOT NULL CHECK(unit_centavos > 0),
    available INTEGER NOT NULL CHECK(available >= 0)
);
INSERT OR IGNORE INTO inventory VALUES ('SN-001', 100000, 1);

CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    buyer TEXT NOT NULL,
    idem_key TEXT NOT NULL,
    sku TEXT NOT NULL REFERENCES inventory(sku),
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    amount INTEGER NOT NULL CHECK(amount > 0),
    expires_at REAL NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('PENDING_PAYMENT','EXPIRED','CONFIRMED')),
    shipment_status TEXT DEFAULT NULL,
    shipment_sequence INTEGER NOT NULL DEFAULT 0,
    UNIQUE(buyer, idem_key)
);

CREATE TABLE IF NOT EXISTS payment_events (
    event_id TEXT PRIMARY KEY,
    payment_id TEXT NOT NULL UNIQUE,
    order_id TEXT NOT NULL REFERENCES orders(id),
    amount INTEGER NOT NULL,
    currency TEXT NOT NULL,
    result TEXT NOT NULL CHECK(result IN ('VERIFIED','PAYMENT_REVIEW'))
);

CREATE TABLE IF NOT EXISTS ledger (
    order_id TEXT PRIMARY KEY REFERENCES orders(id),
    payment_id TEXT NOT NULL UNIQUE REFERENCES payment_events(payment_id),
    gross INTEGER NOT NULL,
    commission INTEGER NOT NULL,
    seller_payable INTEGER NOT NULL,
    CHECK(commission >= 0 AND seller_payable >= 0 AND commission + seller_payable = gross)
);

CREATE TABLE IF NOT EXISTS outbox (
    id INTEGER PRIMARY KEY,
    event_key TEXT NOT NULL UNIQUE,
    kind TEXT NOT NULL CHECK(kind IN ('PaymentVerified.v1','OrderConfirmed.v1','ShipmentStatusUpdated.v1')),
    order_id TEXT NOT NULL REFERENCES orders(id),
    attempts INTEGER NOT NULL DEFAULT 0,
    delivered INTEGER NOT NULL DEFAULT 0 CHECK(delivered IN (0,1))
);

CREATE TABLE IF NOT EXISTS notifications (
    event_key TEXT PRIMARY KEY REFERENCES outbox(event_key),
    order_id TEXT NOT NULL REFERENCES orders(id),
    kind TEXT NOT NULL
);
