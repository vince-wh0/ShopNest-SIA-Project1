"""Domain extensions for ShopNest 4-portal UI & Architecture Fault Lab."""
import json
import sqlite3
import time
from uuid import uuid4


DEMO_ITEMS = [
    ('SN-002', 'seller-kape', 'Davao Tablea Cacao Rounds', 'Pantry', '100% pure roasted Criollo cacao nibs stone-ground into traditional sikwate rounds.', 'https://images.unsplash.com/photo-1606312619070-d48b4c652a52?auto=format&fit=crop&w=900&q=80', 45000, 14),
    ('SN-003', 'seller-habi', 'Handwoven Abel Iloko Throw', 'Home', 'Loom-woven cotton throw from Ilocos Sur with classic binakul geometric weave.', 'https://images.unsplash.com/photo-1584100936595-c0654b55a2e2?auto=format&fit=crop&w=900&q=80', 185000, 5),
    ('SN-004', 'seller-habi', 'Marikina Full-Grain Loafers', 'Footwear', 'Hand-stitched cowhide penny loafers crafted by third-generation Marikina shoemakers.', 'https://images.unsplash.com/photo-1614252235316-8c857d38b5f4?auto=format&fit=crop&w=900&q=80', 349000, 3),
    ('SN-005', 'seller-kape', 'Ceramic Pour-Over Dripper', 'Home', 'Wheel-thrown stoneware V60-style dripper with warm speckled glaze.', 'https://images.unsplash.com/photo-1514432324607-a09d9b4aefdd?auto=format&fit=crop&w=900&q=80', 125000, 8),
    ('SN-006', 'seller-habi', 'Cebu Sun-Dried Mangoes (3-Pack)', 'Pantry', 'Naturally sweet Carabao mangoes sliced and slow-dried in Cebu.', 'https://images.unsplash.com/photo-1553279768-865429fa0078?auto=format&fit=crop&w=900&q=80', 59000, 22),
]


def list_catalog(db):
    count = db.execute("SELECT COUNT(*) FROM inventory").fetchone()[0]
    if count <= 1:
        db.executemany(
            "INSERT OR IGNORE INTO inventory (sku, seller_id, title, category, description, image_url, unit_centavos, available) VALUES (?,?,?,?,?,?,?,?)",
            DEMO_ITEMS,
        )
    rows = db.execute(
        "SELECT sku, seller_id, title, category, description, image_url, unit_centavos, available "
        "FROM inventory ORDER BY sku"
    ).fetchall()
    return [
        {
            "sku": r["sku"],
            "sellerId": r["seller_id"],
            "title": r["title"],
            "category": r["category"],
            "description": r["description"],
            "imageUrl": r["image_url"],
            "unitCentavos": r["unit_centavos"],
            "available": r["available"],
        }
        for r in rows
    ]


def upsert_listing(db, seller_id, payload, sku=None):
    target_sku = sku or payload.get("sku")
    if not target_sku:
        raise ValueError("SKU is required")
    existing = db.execute("SELECT * FROM inventory WHERE sku=?", (target_sku,)).fetchone()
    if existing:
        if existing["seller_id"] != seller_id:
            raise PermissionError("Sellers can only update their own listings")
        title = payload.get("title", existing["title"])
        category = payload.get("category", existing["category"])
        description = payload.get("description", existing["description"])
        image_url = payload.get("imageUrl", existing["image_url"])
        unit_centavos = int(payload.get("unitCentavos", existing["unit_centavos"]))
        available = int(payload.get("available", existing["available"]))
        if unit_centavos <= 0 or available < 0:
            raise ValueError("Price must be > 0 and available >= 0")
        db.execute(
            """UPDATE inventory
               SET title=?, category=?, description=?, image_url=?, unit_centavos=?, available=?
               WHERE sku=?""",
            (title, category, description, image_url, unit_centavos, available, target_sku),
        )
    else:
        title = payload.get("title") or "New Local Product"
        category = payload.get("category") or "Pantry"
        description = payload.get("description") or "Locally sourced product."
        image_url = payload.get("imageUrl") or "https://images.unsplash.com/photo-1559056199-641a0ac8b55e?auto=format&fit=crop&w=900&q=80"
        unit_centavos = int(payload.get("unitCentavos", 50000))
        available = int(payload.get("available", 5))
        if unit_centavos <= 0 or available < 0:
            raise ValueError("Price must be > 0 and available >= 0")
        db.execute(
            """INSERT INTO inventory (sku, seller_id, title, category, description, image_url, unit_centavos, available)
               VALUES (?,?,?,?,?,?,?,?)""",
            (target_sku, seller_id, title, category, description, image_url, unit_centavos, available),
        )
    return list_catalog(db)


def list_orders_for_role(app, db, role, actor_id):
    app.release_expired(db)
    base_sql = """
        SELECT o.*, i.title AS product_title, i.seller_id, i.image_url,
               l.gross, l.commission, l.seller_payable, l.settlement_id,
               pe.payment_id, pe.result AS payment_result
        FROM orders o
        JOIN inventory i ON i.sku = o.sku
        LEFT JOIN ledger l ON l.order_id = o.id
        LEFT JOIN payment_events pe ON pe.order_id = o.id
    """
    if role == "BUYER":
        rows = db.execute(base_sql + " WHERE o.buyer=? ORDER BY o.expires_at DESC", (actor_id,)).fetchall()
    elif role == "SELLER":
        rows = db.execute(base_sql + " WHERE i.seller_id=? ORDER BY o.expires_at DESC", (actor_id,)).fetchall()
    else:
        rows = db.execute(base_sql + " ORDER BY o.expires_at DESC").fetchall()

    result = []
    for r in rows:
        item = app.order_view(r)
        item.update({
            "buyer": r["buyer"],
            "sellerId": r["seller_id"],
            "productTitle": r["product_title"],
            "imageUrl": r["image_url"],
            "paymentId": r["payment_id"],
            "paymentResult": r["payment_result"],
            "commissionCentavos": r["commission"],
            "sellerPayableCentavos": r["seller_payable"],
            "settlementId": r["settlement_id"],
        })
        result.append(item)
    return result


def get_ops_overview(app, db):
    app.release_expired(db)
    orders = list_orders_for_role(app, db, "OPS", "ops-1")
    exceptions = [
        dict(r)
        for r in db.execute("SELECT * FROM exceptions ORDER BY created_at DESC").fetchall()
    ]
    outbox = [
        dict(r)
        for r in db.execute("SELECT * FROM outbox ORDER BY id DESC LIMIT 30").fetchall()
    ]
    notifications = [
        dict(r)
        for r in db.execute("SELECT * FROM notifications ORDER BY rowid DESC LIMIT 30").fetchall()
    ]
    return {
        "orders": orders,
        "exceptions": exceptions,
        "outbox": outbox,
        "notifications": notifications,
        "brokerDown": getattr(app, "broker_down", False),
        "sinkFailing": getattr(app, "sink_failing", False),
    }


def resolve_exception(db, exc_id, actor_id, note):
    row = db.execute("SELECT * FROM exceptions WHERE id=?", (exc_id,)).fetchone()
    if not row:
        raise LookupError("Exception not found")
    db.execute(
        "UPDATE exceptions SET status='RESOLVED', resolved_by=?, resolution_note=? WHERE id=?",
        (actor_id, note or "Reviewed by Operations", exc_id),
    )
    return {"id": exc_id, "status": "RESOLVED", "resolvedBy": actor_id}


def get_finance_ledger(db):
    entries = [
        dict(r)
        for r in db.execute(
            """SELECT l.*, o.sku, o.buyer, i.seller_id, i.title AS product_title
               FROM ledger l
               JOIN orders o ON o.id = l.order_id
               JOIN inventory i ON i.sku = o.sku
               ORDER BY l.order_id DESC"""
        ).fetchall()
    ]
    settlements = [
        dict(r)
        for r in db.execute("SELECT * FROM settlements ORDER BY created_at DESC").fetchall()
    ]
    return {"entries": entries, "settlements": settlements}


def create_settlement(db, seller_id, requested_by):
    rows = db.execute(
        """SELECT l.order_id, l.seller_payable
           FROM ledger l
           JOIN orders o ON o.id = l.order_id
           JOIN inventory i ON i.sku = o.sku
           WHERE i.seller_id=? AND l.settlement_id IS NULL""",
        (seller_id,),
    ).fetchall()
    if not rows:
        raise ValueError("No unsettled ledger entries for this seller")
    total = sum(r["seller_payable"] for r in rows)
    settlement_id = f"STL-{str(uuid4())[:8].upper()}"
    db.execute(
        """INSERT INTO settlements (id, seller_id, total_centavos, status, requested_by, created_at)
           VALUES (?,?,?,'PENDING_APPROVAL',?,?)""",
        (settlement_id, seller_id, total, requested_by, time.time()),
    )
    for r in rows:
        db.execute("UPDATE ledger SET settlement_id=? WHERE order_id=?", (settlement_id, r["order_id"]))
    return {"id": settlement_id, "sellerId": seller_id, "totalCentavos": total, "status": "PENDING_APPROVAL"}


def approve_settlement(db, settlement_id, approver_id):
    row = db.execute("SELECT * FROM settlements WHERE id=?", (settlement_id,)).fetchone()
    if not row:
        raise LookupError("Settlement not found")
    if row["requested_by"] == approver_id:
        raise PermissionError("BR-03 Dual-Approval Violation: A different Finance user must approve this settlement")
    if row["status"] != "PENDING_APPROVAL":
        raise ValueError("Settlement is already approved or disbursed")
    provider_ref = f"PM-PAYOUT-{str(uuid4())[:8].upper()}"
    db.execute(
        "UPDATE settlements SET status='DISBURSED', approved_by=?, provider_ref=? WHERE id=?",
        (approver_id, provider_ref, settlement_id),
    )
    return {"id": settlement_id, "status": "DISBURSED", "approvedBy": approver_id, "providerRef": provider_ref}
