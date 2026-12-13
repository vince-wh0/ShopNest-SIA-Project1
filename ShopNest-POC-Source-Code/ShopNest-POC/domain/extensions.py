"""Domain extensions for ShopNest 4-portal UI & Architecture Fault Lab."""
import re
import time
from uuid import uuid4


DEMO_ITEMS = [
    ('SN-002', 'seller-kape', 'Davao Tablea Cacao Rounds', 'Pantry', '100% pure roasted Criollo cacao nibs stone-ground into traditional sikwate rounds.', 'https://images.unsplash.com/photo-1606312619070-d48b4c652a52?auto=format&fit=crop&w=900&q=80', 45000, 14),
    ('SN-003', 'seller-habi', 'Handwoven Abel Iloko Throw', 'Home', 'Loom-woven cotton throw from Ilocos Sur with classic binakul geometric weave.', 'https://images.unsplash.com/photo-1584100936595-c0654b55a2e2?auto=format&fit=crop&w=900&q=80', 185000, 5),
    ('SN-004', 'seller-habi', 'Marikina Full-Grain Loafers', 'Footwear', 'Hand-stitched cowhide penny loafers crafted by third-generation Marikina shoemakers.', 'https://images.unsplash.com/photo-1614252235316-8c857d38b5f4?auto=format&fit=crop&w=900&q=80', 349000, 3),
    ('SN-005', 'seller-kape', 'Ceramic Pour-Over Dripper', 'Home', 'Wheel-thrown stoneware V60-style dripper with warm speckled glaze.', 'https://images.unsplash.com/photo-1514432324607-a09d9b4aefdd?auto=format&fit=crop&w=900&q=80', 125000, 8),
    ('SN-006', 'seller-habi', 'Cebu Sun-Dried Mangoes (3-Pack)', 'Pantry', 'Naturally sweet Carabao mangoes sliced and slow-dried in Cebu.', 'https://images.unsplash.com/photo-1553279768-865429fa0078?auto=format&fit=crop&w=900&q=80', 59000, 22),
]


def product_image(row):
    if row["sku"] in {"SN-001", *(item[0] for item in DEMO_ITEMS)}:
        return f"/products/{row['sku']}.jpg"
    return row["image_url"]


def list_catalog(db):
    if not db.execute("SELECT 1 FROM inventory WHERE sku='SN-002'").fetchone():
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
            "imageUrl": product_image(r),
            "unitCentavos": r["unit_centavos"],
            "available": r["available"],
        }
        for r in rows
    ]


def upsert_listing(db, seller_id, payload, sku=None):
    target_sku = sku or payload.get("sku")
    if not isinstance(target_sku, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", target_sku):
        raise ValueError("SKU is required")
    existing = db.execute("SELECT * FROM inventory WHERE sku=?", (target_sku,)).fetchone()
    if sku and not existing:
        raise LookupError("Listing not found")
    for field in ("unitCentavos", "available"):
        if field in payload and (type(payload[field]) is not int or payload[field] > 1000000000):
            raise ValueError("Supply whole-number stock and centavos up to 1 billion")
    for field in ("title", "description", "category", "imageUrl"):
        if field in payload and (not isinstance(payload[field], str) or not payload[field].strip()):
            raise ValueError(f"Invalid {field}")
    if existing:
        if payload.get("expectedAvailable", existing["available"]) != existing["available"]:
            raise ValueError("Stock has changed. Refresh the listing before saving.")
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


def list_orders_for_role(app, db, role, actor_id, order_id=None):
    app.release_expired(db)
    base_sql = """
        SELECT o.*, i.title AS product_title, i.seller_id, i.image_url,
               l.gross, l.commission, l.seller_payable, l.settlement_id,
               pe.payment_id, pe.result AS payment_result, s.status AS payout_status,
               s.provider_ref, e.status AS review_status, e.resolution_note,
               (SELECT count(*) FROM notifications n WHERE n.order_id=o.id) AS notices,
               (SELECT status FROM exceptions WHERE order_id=o.id AND payment_id='DISPUTE'
                  ORDER BY created_at DESC LIMIT 1) AS dispute
        FROM orders o
        JOIN inventory i ON i.sku = o.sku
        LEFT JOIN balances l ON l.order_id = o.id
        LEFT JOIN settlements s ON s.id=l.settlement_id
        LEFT JOIN payment_events pe ON pe.payment_id=COALESCE(l.payment_id,
            (SELECT payment_id FROM exceptions WHERE order_id=o.id AND payment_id!='DISPUTE'
             ORDER BY created_at DESC, id DESC LIMIT 1))
        LEFT JOIN exceptions e ON e.order_id=o.id AND e.payment_id=pe.payment_id
        WHERE 1=1
    """
    params = []
    if role in ("BUYER", "SELLER"):
        base_sql += " AND o.buyer=?" if role == "BUYER" else " AND i.seller_id=?"
        params.append(actor_id)
    elif role not in ("OPS", "FINANCE"):
        raise PermissionError("Unknown role")
    if order_id:
        base_sql += " AND o.id=?"
        params.append(order_id)
    rows = db.execute(base_sql + " ORDER BY o.created_at DESC, o.expires_at DESC", params).fetchall()

    result = []
    for r in rows:
        item = app.order_view(r)
        item.update({
            "buyer": r["buyer"],
            "payoutStatus": r["payout_status"],
            "providerRef": r["provider_ref"],
            "reviewStatus": r["review_status"],
            "dispute": r["dispute"],
            "notices": r["notices"],
            "sellerId": r["seller_id"],
            "productTitle": r["product_title"],
            "imageUrl": product_image(r),
            "paymentId": r["payment_id"],
            "paymentResult": r["payment_result"],
            "commissionCentavos": r["commission"],
            "sellerPayableCentavos": r["seller_payable"],
            "settlementId": r["settlement_id"],
        })
        if role == "BUYER":
            for field in ("commissionCentavos", "sellerPayableCentavos", "settlementId", "payoutStatus", "providerRef"):
                item.pop(field)
        result.append(item)
    return result


def get_ops_overview(app, db):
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
        for r in db.execute("SELECT n.* FROM notifications n JOIN outbox o ON n.event_key=o.event_key ORDER BY o.id DESC LIMIT 30").fetchall()
    ]
    lab = db.execute("SELECT * FROM lab").fetchone()
    return {
        "orders": orders,
        "exceptions": exceptions,
        "outbox": outbox,
        "notifications": notifications,
        "brokerDown": bool(lab["broker_down"]),
        "sinkFailing": bool(lab["sink_failing"]),
    }


def resolve_exception(db, exc_id, actor_id, note):
    row = db.execute("SELECT * FROM exceptions WHERE id=?", (exc_id,)).fetchone()
    if not row:
        raise LookupError("Exception not found")
    if row["status"] != "OPEN":
        raise ValueError("Already reviewed")
    if not isinstance(note, str) or not note.strip() or len(note)>500:
        raise ValueError("Enter a resolution of up to 500 characters")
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
               FROM balances l
               JOIN orders o ON o.id = l.order_id
               JOIN inventory i ON i.sku = o.sku
               ORDER BY l.order_id DESC"""
        ).fetchall()
    ]
    settlements = [
        dict(r)
        for r in db.execute("SELECT * FROM settlements ORDER BY created_at DESC").fetchall()
    ]
    corrections = [dict(r) for r in db.execute("SELECT * FROM adjustments ORDER BY created_at DESC").fetchall()]
    return {"entries": entries, "settlements": settlements, "adjustments": corrections}


def create_settlement(db, seller_id, requested_by):
    rows = db.execute(
        """SELECT l.order_id, l.seller_payable
           FROM balances l
           JOIN orders o ON o.id = l.order_id
           JOIN inventory i ON i.sku = o.sku
           WHERE i.seller_id=? AND l.settlement_id IS NULL""",
        (seller_id,),
    ).fetchall()
    if not rows:
        raise ValueError("No unsettled ledger entries for this seller")
    if db.execute("""SELECT 1 FROM adjustments a JOIN orders o ON a.order_id=o.id
                     JOIN inventory i ON o.sku=i.sku WHERE i.seller_id=? AND a.approved_by IS NULL""",
                  (seller_id,)).fetchone():
        raise ValueError("Approve pending corrections before requesting a payout")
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
    if row["status"] == "DISBURSED" and row["approved_by"] == approver_id:
        return {"id": settlement_id, "status": "DISBURSED", "approvedBy": approver_id, "providerRef": row["provider_ref"]}
    if row["status"] != "PENDING_APPROVAL":
        raise ValueError("Settlement is already approved or disbursed")
    provider_ref = f"PM-PAYOUT-{str(uuid4())[:8].upper()}"
    db.execute(
        "UPDATE settlements SET status='DISBURSED', approved_by=?, provider_ref=? WHERE id=?",
        (approver_id, provider_ref, settlement_id),
    )
    return {"id": settlement_id, "status": "DISBURSED", "approvedBy": approver_id, "providerRef": provider_ref}


def request_adjustment(db, actor, payload):
    order, reason, reference = (payload.get(k) for k in ("orderId", "reason", "reference"))
    delta = payload.get("deltaCentavos")
    if any(not isinstance(v, str) or not v.strip() or len(v) > 500 for v in (order, reason, reference)):
        raise ValueError("Supply the order, reason and correction reference")
    if type(delta) is not int or not delta:
        raise ValueError("Enter a nonzero correction in centavos")
    reason, reference = reason.strip(), reference.strip()
    existing = db.execute("SELECT * FROM adjustments WHERE reference=?", (reference,)).fetchone()
    if existing:
        if (existing["requested_by"], existing["order_id"], existing["delta_centavos"], existing["reason"]) != (
            actor, order, delta, reason
        ):
            raise ValueError("Correction reference already used")
        return dict(existing)
    entry = db.execute("SELECT * FROM balances WHERE order_id=? AND settlement_id IS NULL", (order,)).fetchone()
    if not entry or not -entry["seller_payable"] < delta <= entry["commission"]:
        raise ValueError("Select an unbatched order and keep seller share positive and commission nonnegative")
    if db.execute("SELECT 1 FROM adjustments WHERE order_id=? AND approved_by IS NULL", (order,)).fetchone():
        raise ValueError("This order already has a pending adjustment")
    key = f"ADJ-{uuid4()}"
    db.execute("""INSERT INTO adjustments(id,order_id,reference,reason,delta_centavos,requested_by,created_at)
                  VALUES (?,?,?,?,?,?,?)""", (key, order, reference, reason, delta, actor, time.time()))
    return dict(db.execute("SELECT * FROM adjustments WHERE id=?", (key,)).fetchone())


def approve_adjustment(db, actor, key):
    row = db.execute("SELECT * FROM adjustments WHERE id=?", (key,)).fetchone()
    if not row:
        raise LookupError("Adjustment not found")
    if row["requested_by"] == actor:
        raise PermissionError("A second Finance officer must approve the correction")
    db.execute("UPDATE adjustments SET approved_by=?,approved_at=? WHERE id=? AND approved_by IS NULL",
               (actor, time.time(), key))
    return dict(db.execute("SELECT * FROM adjustments WHERE id=?", (key,)).fetchone())
