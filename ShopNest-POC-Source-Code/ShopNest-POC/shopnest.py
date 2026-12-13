"""Local ShopNest checkout proof of concept. All accounts and providers are fixtures."""
import argparse
from datetime import datetime, timezone
import os
from threading import Event, Thread
from contextlib import closing, contextmanager
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit
from uuid import uuid4

from domain import extensions as ext

BUYERS = {"fixture-buyer-alex": "alex", "fixture-buyer-sam": "sam"}
ACTORS = {f"fixture-{actor}": (role, actor) for role, actors in
          [("SELLER", ("seller-kape", "seller-habi")), ("OPS", ("ops-1",)),
           ("FINANCE", ("fin-1", "fin-2"))] for actor in actors}
ACTORS.update({token: ("BUYER", buyer) for token, buyer in BUYERS.items()})
DEFAULT_DB = "shopnest.sqlite3"
SCHEMA = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
WEB_ROOT = Path(__file__).with_name("web")
WEB_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}
DEMO_SKU = "SN-001"


class Problem(Exception):
    def __init__(self, status, message):
        self.status = status
        super().__init__(message)


def sign_fixture(secret, body):
    return hmac.new(secret, body, hashlib.sha256).hexdigest()


def positive_integer(value):
    return type(value) is int and value > 0


class ShopNest:
    def __init__(self, path, clock=time.time, hold_seconds=120):
        self.distributed = str(path).startswith("postgresql://")
        self.path = path
        self.clock = clock
        self.hold_seconds = hold_seconds
        if self.distributed:
            return
        with closing(self.connect()) as db:
            self.migrate_legacy_tables(db)
            db.executescript(SCHEMA)

    @staticmethod
    def migrate_legacy_tables(db):
        migrations = {
            "inventory": [
                ("seller_id", "TEXT NOT NULL DEFAULT 'seller-kape'"),
                ("title", "TEXT NOT NULL DEFAULT 'Batangas Barako Roast (250g)'"),
                ("category", "TEXT NOT NULL DEFAULT 'Pantry'"),
                ("description", "TEXT NOT NULL DEFAULT 'Single-origin whole bean Liberica roasted in Lipa, Batangas.'"),
                ("image_url", "TEXT NOT NULL DEFAULT 'https://images.unsplash.com/photo-1559056199-641a0ac8b55e?auto=format&fit=crop&w=900&q=80'"),
            ],
            "orders": [
                ("commission_version", "TEXT NOT NULL DEFAULT 'PH-10-v1'"),
                ("created_at", "REAL NOT NULL DEFAULT 0"),
            ],
            "outbox": [("payload", "TEXT")],
            "ledger": [
                ("settlement_id", "TEXT DEFAULT NULL"),
            ],
        }
        for table, cols in migrations.items():
            existing = {r["name"] for r in db.execute(f"PRAGMA table_info({table})").fetchall()}
            if not existing:
                continue
            for col_name, col_def in cols:
                if col_name not in existing:
                    db.execute(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}")

    def connect(self):
        if self.distributed:
            from domain.postgres import connect
            return connect(self.path)
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def transaction(self):
        with closing(self.connect()) as db:
            if self.distributed:
                # Match the local single-writer POC across service processes.
                db.execute("SELECT pg_advisory_xact_lock(301)")
            else:
                db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    def release_expired(self, db):
        for order in db.execute(
            "SELECT id, sku, quantity FROM orders WHERE status='PENDING_PAYMENT' AND expires_at<=? AND NOT EXISTS (SELECT 1 FROM ledger WHERE order_id=orders.id)",
            (self.clock(),),
        ).fetchall():
            db.execute("UPDATE inventory SET available=available+? WHERE sku=?", (order["quantity"], order["sku"]))
            db.execute("UPDATE orders SET status='EXPIRED' WHERE id=?", (order["id"],))

    def checkout(self, buyer, key, sku, quantity):
        if not key or len(key) > 128 or not isinstance(sku, str) or not positive_integer(quantity) or quantity > 100:
            raise Problem(400, "Supply an idempotency key, SKU, and a quantity from 1 to 100")
        with self.transaction() as db:
            self.release_expired(db)
            prior = db.execute("SELECT * FROM orders WHERE buyer=? AND idem_key=?", (buyer, key)).fetchone()
            if prior:
                if (prior["sku"], prior["quantity"]) != (sku, quantity):
                    raise Problem(409, "Idempotency key already used for a different order")
                return 200, self.order_view(prior)
            product = db.execute("SELECT * FROM inventory WHERE sku=?", (sku,)).fetchone()
            if not product:
                raise Problem(404, "Unknown SKU")
            result = db.execute("UPDATE inventory SET available=available-? WHERE sku=? AND available>=?",
                                (quantity, sku, quantity))
            if not result.rowcount:
                raise Problem(409, "Insufficient stock")
            order_id = str(uuid4())
            db.execute(
                """INSERT INTO orders(id,buyer,idem_key,sku,quantity,amount,expires_at,created_at,status)
                   VALUES (?,?,?,?,?,?,?,?,'PENDING_PAYMENT')""",
                (order_id, buyer, key, sku, quantity, product["unit_centavos"]*quantity,
                 self.clock()+self.hold_seconds, self.clock()),
            )
            row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            return 201, self.order_view(row)

    @staticmethod
    def order_view(row):
        return {
            "checkoutUrl": f"/?checkout={row['id']}",
            "reservationId": f"hold-{row['id']}", "createdAt": row["created_at"],
            "commissionVersion": row["commission_version"],
            "unitCentavos": row["amount"] // row["quantity"],
            "shipmentSequence": row["shipment_sequence"],
            "orderId": row["id"], "sku": row["sku"], "quantity": row["quantity"],
            "amountCentavos": row["amount"], "currency": "PHP", "status": row["status"],
            "expiresAt": row["expires_at"], "shipmentStatus": row["shipment_status"],
        }

    def order(self, buyer, order_id):
        with self.transaction() as db:
            self.release_expired(db)
            row = db.execute("SELECT * FROM orders WHERE id=? AND buyer=?", (order_id, buyer)).fetchone()
        if not row:
            raise Problem(404, "Order not found")
        return self.order_view(row)

    def demo_catalog(self):
        with self.transaction() as db:
            self.release_expired(db)
            item = db.execute("SELECT * FROM inventory WHERE sku=?", (DEMO_SKU,)).fetchone()
        return {"sku": DEMO_SKU, "name": "ShopNest Canvas Tote", "currency": "PHP",
                "unitCentavos": item["unit_centavos"], "available": item["available"]}

    def demo_action(self, buyer, order_id, action):
        order = self.order(buyer, order_id)
        if action == "payment":
            event = {"type": "payment.paid", "eventId": f"demo-event:{order_id}",
                     "paymentId": f"demo-pay:{order_id}", "orderId": order_id,
                     "amountCentavos": order["amountCentavos"], "currency": "PHP"}
            result = self.payment(event)
        else:
            sequence = {"SHIPPED": 1, "DELIVERED": 2}.get(action)
            if sequence is None:
                raise Problem(400, "Unknown demo action")
            result = self.shipment({"orderId": order_id, "sequence": sequence, "status": action})
        self.drain()
        return {"order": self.order(buyer, order_id), **result}

    def queue(self, db, kind, order_id, key, **fields):
        payload = {
            "eventId": key, "eventType": kind, "schemaVersion": "1.0",
            "occurredAt": datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(),
            "aggregateId": order_id, "correlationId": order_id,
            "data": {"orderId": order_id, **fields},
        }
        db.execute("INSERT INTO outbox(event_key,kind,order_id,payload) VALUES (?,?,?,?) ON CONFLICT DO NOTHING",
                   (key, kind, order_id, json.dumps(payload)))

    def simulate(self, buyer, order_id, mode):
        if not isinstance(order_id, str) or mode not in ("EXACT", "EXPIRE_FIRST", "WRONG_AMOUNT"):
            raise Problem(400, "Invalid simulation")
        with self.transaction() as db:
            self.release_expired(db)
            row = db.execute("SELECT * FROM orders WHERE id=? AND buyer=?", (order_id, buyer)).fetchone()
            if not row:
                raise Problem(404, "Order not found")
            if row["status"] != "PENDING_PAYMENT" or db.execute(
                "SELECT 1 FROM payment_events WHERE order_id=?", (order_id,)
            ).fetchone():
                raise Problem(409, "Checkout closed. Check your order for payment status.")
            if mode == "EXPIRE_FIRST":
                db.execute("UPDATE orders SET expires_at=? WHERE id=?", (self.clock(), order_id))
                self.release_expired(db)
            event = {"type": "payment.paid", "eventId": f"evt-{uuid4()}", "paymentId": f"pay-{uuid4()}",
                     "orderId": order_id, "currency": "PHP",
                     "amountCentavos": row["amount"] + (1 if mode == "WRONG_AMOUNT" else 0)}
            return self.record_payment(db, event)

    def payment(self, event):
        required = ("eventId", "paymentId", "orderId", "currency")
        if any(not isinstance(event.get(key), str) or not event[key] or len(event[key]) > 128
               for key in required) or not positive_integer(event.get("amountCentavos")) or event["amountCentavos"] > 2**63-1:
            raise Problem(400, "Invalid payment fixture")
        if event.get("type") != "payment.paid":
            raise Problem(400, "Only the payment.paid fixture is supported")
        with self.transaction() as db:
            self.release_expired(db)
            return self.record_payment(db, event)

    def record_payment(self, db, event):
        event_id, payment_id = event["eventId"], event["paymentId"]
        order_id, currency = event["orderId"], event["currency"]
        if db.execute("SELECT 1 FROM payment_events WHERE event_id=?", (event_id,)).fetchone():
            return {"result": "DUPLICATE"}
        if db.execute("SELECT 1 FROM payment_events WHERE payment_id=?", (payment_id,)).fetchone():
            return {"result": "DUPLICATE"}
        row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if not row:
            raise Problem(404, "Order not found")
        verified = (row["status"] == "PENDING_PAYMENT" and currency == "PHP"
                    and event["amountCentavos"] == row["amount"]
                    and not db.execute("SELECT 1 FROM ledger WHERE order_id=?", (order_id,)).fetchone())
        result = "VERIFIED" if verified else "PAYMENT_REVIEW"
        db.execute("INSERT INTO payment_events VALUES (?,?,?,?,?,?)",
                   (event_id, payment_id, order_id, event["amountCentavos"], currency, result))
        if verified:
            gross = row["amount"]
            commission = gross // 10
            db.execute(
                "INSERT INTO ledger (order_id, payment_id, gross, commission, seller_payable) VALUES (?,?,?,?,?)",
                (order_id, payment_id, gross, commission, gross - commission),
            )
            if not self.distributed:
                db.execute("UPDATE orders SET status='CONFIRMED' WHERE id=?", (order_id,))
            self.queue(db, "PaymentVerified.v1", order_id, f"verified:{order_id}",
                       paymentId=payment_id, amountMinor=gross, currency="PHP")
        else:
            reason = "Hold expired before payment" if row["status"] != "PENDING_PAYMENT" else (
                f"Amount or currency mismatch. Received {event['amountCentavos']} minor units ({currency}), "
                f"expected {row['amount']} centavos (PHP)."
            )
            if db.execute("SELECT 1 FROM ledger WHERE order_id=?", (order_id,)).fetchone():
                reason = "Additional payment on a paid order"
            db.execute(
                "INSERT OR IGNORE INTO exceptions (id, order_id, payment_id, reason, status, created_at) VALUES (?,?,?,?,'OPEN',?)",
                (f"EXC-{str(uuid4())[:8].upper()}", order_id, payment_id, reason, self.clock()),
            )
        return {"result": result}

    def shipment(self, event, seller=None):
        order_id = event.get("orderId")
        sequence = event.get("sequence")
        status = event.get("status")
        if not isinstance(order_id, str) or not positive_integer(sequence) or sequence > 2**63-1 or status not in ("SHIPPED", "DELIVERED"):
            raise Problem(400, "Invalid shipment fixture")
        with self.transaction() as db:
            row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            if not row:
                raise Problem(404, "Order not found")
            if seller and not db.execute("SELECT 1 FROM inventory WHERE sku=? AND seller_id=?",
                                         (row["sku"], seller)).fetchone():
                raise Problem(404, "Order not found")
            if row["status"] != "CONFIRMED":
                raise Problem(409, "Order has not been released")
            if sequence <= row["shipment_sequence"] or row["shipment_status"] == "DELIVERED":
                return {"result": "IGNORED"}
            db.execute("UPDATE orders SET shipment_status=?, shipment_sequence=? WHERE id=?",
                       (status, sequence, order_id))
            self.queue(db, "ShipmentStatusUpdated.v1", order_id, f"shipment:{order_id}:{sequence}", status=status, sequence=sequence)
            return {"result": "ACCEPTED"}

    def drain(self, *, broker_available=True, notification_available=True, limit=100):
        """Process durable events through a local worker with simulated outages."""
        if self.distributed or not broker_available:
            return 0
        processed = 0
        for _ in range(limit):
            with self.transaction() as db:
                lab = db.execute("SELECT * FROM lab").fetchone()
                if lab["broker_down"]:
                    break
                event = db.execute("SELECT * FROM outbox WHERE delivered=0 ORDER BY id LIMIT 1").fetchone()
                if not event:
                    break
                key, order_id, kind = event["event_key"], event["order_id"], event["kind"]
                db.execute("UPDATE outbox SET attempts=attempts+1 WHERE id=?", (event["id"],))
                if kind == "PaymentVerified.v1":
                    self.queue(db, "OrderConfirmed.v1", order_id, f"confirmed:{order_id}", status="CONFIRMED")
                else:
                    if lab["sink_failing"] or not notification_available:
                        break
                    db.execute("INSERT OR IGNORE INTO notifications VALUES (?,?,?)", (key, order_id, kind))
                db.execute("UPDATE outbox SET delivered=1 WHERE id=?", (event["id"],))
                processed += 1
        return processed


def http_server(app, secret, port):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send_json(self, status, payload):
            self.send_body(status, json.dumps(payload).encode(), "application/json")

        def send_body(self, status, body, content_type):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def read_body(self, signed):
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                raise Problem(400, "Invalid Content-Length")
            if not 0 < length <= 8192:
                raise Problem(400, "Request body must contain 1–8192 bytes")
            raw = self.rfile.read(length)
            if signed:
                claimed = self.headers.get("X-ShopNest-Fixture-Signature", "")
                if not claimed.isascii() or not hmac.compare_digest(claimed, sign_fixture(secret, raw)):
                    raise Problem(401, "Invalid fixture signature")
            try:
                data = json.loads(raw)
            except (UnicodeDecodeError, ValueError):
                raise Problem(400, "Expected JSON")
            if not isinstance(data, dict):
                raise Problem(400, "Expected a JSON object")
            return data

        def actor(self, required=None):
            auth = self.headers.get("Authorization", "")
            actor = ACTORS.get(auth[7:]) if auth.startswith("Bearer ") else None
            if not actor:
                raise Problem(401, "Fixture bearer token required")
            if required and actor[0] != required:
                raise Problem(403, "This account cannot perform that action")
            return actor

        def buyer(self):
            return self.actor("BUYER")[1]

        def route(self):
            path = urlsplit(self.path).path
            if self.command == "GET" and path == "/health":
                return 200, {"status": "ok"}
            for prefix, role in (("/v1/ops/", "OPS"), ("/v1/fault-lab/", "OPS"),
                                 ("/v1/finance/", "FINANCE"), ("/v1/seller/", "SELLER")):
                if path.startswith(prefix):
                    self.actor(role)
            if self.command == "GET" and path == "/v1/catalog":
                with app.transaction() as db:
                    app.release_expired(db)
                    return 200, {"items": ext.list_catalog(db)}
            if self.command == "POST" and path == "/v1/seller/listings":
                _, actor_id = self.actor()
                payload = self.read_body(False)
                try:
                    with app.transaction() as db:
                        return 201, {"items": ext.upsert_listing(db, actor_id, payload)}
                except PermissionError as err:
                    raise Problem(403, str(err))
                except ValueError as err:
                    raise Problem(400, str(err))
            if self.command == "PATCH" and path.startswith("/v1/seller/listings/"):
                _, actor_id = self.actor()
                sku = path.removeprefix("/v1/seller/listings/")
                payload = self.read_body(False)
                try:
                    with app.transaction() as db:
                        return 200, {"items": ext.upsert_listing(db, actor_id, payload, sku=sku)}
                except PermissionError as err:
                    raise Problem(403, str(err))
                except ValueError as err:
                    raise Problem(400, str(err))
            if self.command == "GET" and path == "/v1/orders":
                role, actor_id = self.actor()
                with app.transaction() as db:
                    return 200, {"orders": ext.list_orders_for_role(app, db, role, actor_id)}
            if self.command == "GET" and path == "/v1/demo/catalog":
                return 200, app.demo_catalog()
            if self.command == "POST" and path == "/v1/demo/actions":
                buyer = self.buyer()
                payload = self.read_body(False)
                order_id, action = payload.get("orderId"), payload.get("action")
                if not isinstance(order_id, str) or not isinstance(action, str):
                    raise Problem(400, "Order ID and action required")
                return 200, app.demo_action(buyer, order_id, action)
            if self.command == "POST" and path == "/v1/orders":
                buyer = self.buyer()
                payload = self.read_body(False)
                return app.checkout(buyer, self.headers.get("Idempotency-Key"), payload.get("sku"), payload.get("quantity"))
            if self.command == "POST" and path.startswith("/v1/orders/") and path.endswith("/dispatch"):
                order_id = path.removeprefix("/v1/orders/").removesuffix("/dispatch")
                payload = self.read_body(False)
                status = payload.get("status", "SHIPPED")
                seq = payload.get("sequence", 1 if status == "SHIPPED" else 2)
                return 200, app.shipment({"orderId": order_id, "status": status, "sequence": seq},
                                         self.actor("SELLER")[1])
            if self.command == "GET" and path.startswith("/v1/orders/") and path.count("/") == 3 and not path.endswith("/"):
                with app.transaction() as db:
                    orders = ext.list_orders_for_role(app, db, *self.actor(), path.removeprefix("/v1/orders/"))
                    if not orders:
                        raise Problem(404, "Order not found")
                    return 200, orders[0]
            if self.command == "POST" and path.endswith("/disputes") and path.startswith("/v1/orders/"):
                buyer = self.buyer()
                order_id = path.split("/")[3]
                reason = self.read_body(False).get("reason")
                if not isinstance(reason, str) or not reason.strip() or len(reason)>500:
                    raise Problem(400, "Enter a reason of up to 500 characters")
                with app.transaction() as db:
                    if not db.execute("SELECT 1 FROM orders WHERE id=? AND buyer=?", (order_id, buyer)).fetchone():
                        raise Problem(404, "Order not found")
                    if db.execute("SELECT 1 FROM exceptions WHERE order_id=? AND payment_id='DISPUTE'", (order_id,)).fetchone():
                        raise Problem(409, "A dispute already exists for this order")
                    ref = f"EXC-{str(uuid4())[:8].upper()}"
                    db.execute("""INSERT INTO exceptions(id,order_id,payment_id,reason,status,created_at)
                                  VALUES (?,?,'DISPUTE',?,'OPEN',?)""", (ref, order_id, reason.strip(), app.clock()))
                    return 201, {"id": ref}
            if self.command == "POST" and path == "/v1/payments/simulate-checkout":
                payload = self.read_body(False)
                return 200, app.simulate(self.buyer(), payload.get("orderId"), payload.get("mode", "EXACT"))
            if self.command == "POST" and path == "/v1/webhooks/paymongo":
                return 200, app.payment(self.read_body(True))
            if self.command == "POST" and path == "/v1/webhooks/carrier":
                return 200, app.shipment(self.read_body(True))
            if self.command == "GET" and path == "/v1/ops/overview":
                with app.transaction() as db:
                    return 200, ext.get_ops_overview(app, db)
            if self.command == "POST" and path.startswith("/v1/ops/exceptions/") and path.endswith("/resolve"):
                _, actor_id = self.actor()
                exc_id = path.removeprefix("/v1/ops/exceptions/").removesuffix("/resolve")
                payload = self.read_body(False)
                try:
                    with app.transaction() as db:
                        return 200, ext.resolve_exception(db, exc_id, actor_id, payload.get("note"))
                except LookupError as err:
                    raise Problem(404, str(err))
            if self.command == "GET" and path == "/v1/finance/ledger":
                with app.transaction() as db:
                    return 200, ext.get_finance_ledger(db)
            if self.command == "POST" and path == "/v1/finance/adjustments":
                payload = self.read_body(False)
                with app.transaction() as db:
                    return 201, ext.request_adjustment(db, self.actor()[1], payload)
            if self.command == "POST" and path.startswith("/v1/finance/adjustments/") and path.endswith("/approve"):
                with app.transaction() as db:
                    return 200, ext.approve_adjustment(db, self.actor()[1], path.split("/")[4])
            if self.command == "POST" and path == "/v1/finance/settlements":
                _, actor_id = self.actor()
                payload = self.read_body(False)
                if not isinstance(payload.get("sellerId"), str):
                    raise Problem(400, "Supply a seller ID")
                try:
                    with app.transaction() as db:
                        return 201, ext.create_settlement(db, payload.get("sellerId"), actor_id)
                except ValueError as err:
                    raise Problem(400, str(err))
            if self.command == "POST" and path.startswith("/v1/finance/settlements/") and path.endswith("/approve"):
                _, actor_id = self.actor()
                stl_id = path.removeprefix("/v1/finance/settlements/").removesuffix("/approve")
                try:
                    with app.transaction() as db:
                        return 200, ext.approve_settlement(db, stl_id, actor_id)
                except LookupError as err:
                    raise Problem(404, str(err))
                except PermissionError as err:
                    raise Problem(403, str(err))
                except ValueError as err:
                    raise Problem(400, str(err))
            switches = {"/v1/fault-lab/broker-toggle": ("broker_down", "brokerDown"),
                        "/v1/fault-lab/sink-toggle": ("sink_failing", "sinkFailing")}
            if self.command == "POST" and path in switches:
                field, name = switches[path]
                down = self.read_body(False).get("down")
                if type(down) is not bool:
                    raise Problem(400, "Supply a boolean down value")
                with app.transaction() as db:
                    db.execute(f"UPDATE lab SET {field}=?", (int(down),))
                    if app.distributed and field == "sink_failing" and not down:
                        db.execute("UPDATE outbox SET failed=FALSE, published_at=NULL WHERE failed")
                if not down:
                    app.drain()
                return 200, {name: down}
            if self.command == "POST" and path == "/v1/fault-lab/drain":
                processed = app.drain()
                return 200, {"processed": processed}
            raise Problem(404, "Route not found")

        def handle_route(self):
            path = urlsplit(self.path).path
            dist_root = WEB_ROOT / "dist"
            if self.command == "GET" and dist_root.exists() and not path.startswith("/v1/") and path != "/health":
                rel = path.lstrip("/") or "index.html"
                candidate = (dist_root / rel).resolve()
                if candidate.is_file() and candidate.is_relative_to(dist_root.resolve()):
                    ctype, _ = mimetypes.guess_type(str(candidate))
                    self.send_body(200, candidate.read_bytes(), ctype or "application/octet-stream")
                    return
                if "." not in Path(rel).name:
                    self.send_body(200, (dist_root / "index.html").read_bytes(), "text/html; charset=utf-8")
                    return
            if self.command == "GET" and path in WEB_FILES:
                file, content_type = WEB_FILES[path]
                self.send_body(200, (WEB_ROOT / file).read_bytes(), content_type)
                return
            try:
                status, payload = self.route()
            except PermissionError as error:
                status, payload = 403, {"error": str(error)}
            except LookupError as error:
                status, payload = 404, {"error": str(error)}
            except ValueError as error:
                status, payload = 400, {"error": str(error)}
            except Problem as error:
                status, payload = error.status, {"error": str(error)}
            self.send_json(status, payload)

        do_GET = do_POST = do_PATCH = handle_route

    return ThreadingHTTPServer(("0.0.0.0" if app.distributed else "127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["serve", "drain"])
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--hold-seconds", type=int, default=120)
    args = parser.parse_args()
    if args.hold_seconds < 1:
        parser.error("Hold must be positive")
    app = ShopNest(os.environ.get("SHOPNEST_POSTGRES", args.db), hold_seconds=args.hold_seconds)
    if args.command == "drain":
        print(f"Processed events: {app.drain()}")
        return
    secret = os.environ.get("SHOPNEST_FIXTURE_SECRET")
    if not secret:
        parser.error("Set SHOPNEST_FIXTURE_SECRET to a local fixture value")
    if not app.distributed or os.environ.get("SHOPNEST_SERVICE") == "inventory":
        with app.transaction() as db:
            ext.list_catalog(db)
    stop = Event()

    def work():
        if app.distributed:
            from domain.broker import run
            run(app, stop)
            return
        while not stop.wait(1):
            with app.transaction() as db:
                app.release_expired(db)
            app.drain()

    worker = Thread(target=work, daemon=True)
    worker.start()
    with http_server(app, secret.encode(), args.port) as server:
        print(f"ShopNest local POC listening on http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join(timeout=3)


if __name__ == "__main__":
    main()
