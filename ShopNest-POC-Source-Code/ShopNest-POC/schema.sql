CREATE TABLE IF NOT EXISTS inventory (
    sku TEXT PRIMARY KEY,
    seller_id TEXT NOT NULL DEFAULT 'seller-kape',
    title TEXT NOT NULL DEFAULT 'Batangas Barako Roast (250g)',
    category TEXT NOT NULL DEFAULT 'Pantry',
    description TEXT NOT NULL DEFAULT 'Single-origin whole bean Liberica roasted in Lipa, Batangas.',
    image_url TEXT NOT NULL DEFAULT 'https://images.unsplash.com/photo-1559056199-641a0ac8b55e?auto=format&fit=crop&w=900&q=80',
    unit_centavos INTEGER NOT NULL CHECK(unit_centavos > 0),
    available INTEGER NOT NULL CHECK(available >= 0)
);

INSERT OR IGNORE INTO inventory (sku, seller_id, title, category, description, image_url, unit_centavos, available) VALUES
    ('SN-001', 'seller-kape', 'Batangas Barako Roast (250g)', 'Pantry', 'Single-origin whole bean Liberica roasted in Lipa, Batangas. Bold, dark-chocolate finish.', 'https://images.unsplash.com/photo-1559056199-641a0ac8b55e?auto=format&fit=crop&w=900&q=80', 100000, 1);

CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('BUYER','SELLER','OPS','FINANCE')),
    seller_id TEXT DEFAULT NULL
);

INSERT OR IGNORE INTO users (id, name, role, seller_id) VALUES
    ('alex', 'Alex Reyes (Buyer)', 'BUYER', NULL),
    ('sam', 'Sam Cruz (Buyer)', 'BUYER', NULL),
    ('seller-kape', 'Kape & Cacao Co.', 'SELLER', 'seller-kape'),
    ('seller-habi', 'Habi & Leather Studio', 'SELLER', 'seller-habi'),
    ('ops-1', 'Marco Santos (Operations)', 'OPS', NULL),
    ('fin-1', 'Elena Lim (Finance Officer)', 'FINANCE', NULL),
    ('fin-2', 'Rafael Tan (Finance Approver)', 'FINANCE', NULL);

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
    created_at REAL NOT NULL DEFAULT 0,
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
    settlement_id TEXT DEFAULT NULL,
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

CREATE TABLE IF NOT EXISTS exceptions (
    id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(id),
    payment_id TEXT NOT NULL,
    reason TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('OPEN','RESOLVED')),
    resolved_by TEXT DEFAULT NULL,
    resolution_note TEXT DEFAULT NULL,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS settlements (
    id TEXT PRIMARY KEY,
    seller_id TEXT NOT NULL,
    total_centavos INTEGER NOT NULL CHECK(total_centavos > 0),
    status TEXT NOT NULL CHECK(status IN ('PENDING_APPROVAL','APPROVED','DISBURSED')),
    requested_by TEXT NOT NULL,
    approved_by TEXT DEFAULT NULL,
    provider_ref TEXT DEFAULT NULL,
    created_at REAL NOT NULL
);
