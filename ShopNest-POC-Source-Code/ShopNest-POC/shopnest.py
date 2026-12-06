"""Local ShopNest checkout proof of concept. All accounts and providers are fixtures."""
import argparse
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
        self.path = path
        self.clock = clock
        self.hold_seconds = hold_seconds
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
                ("created_at", "REAL NOT NULL DEFAULT 0"),
            ],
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
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys = ON")
        return db

    @contextmanager
    def transaction(self):
        with closing(self.connect()) as db:
            db.execute("BEGIN IMMEDIATE")
            with db:
                yield db

    def release_expired(self, db):
        for order in db.execute(
            "SELECT id, sku, quantity FROM orders WHERE status='PENDING_PAYMENT' AND expires_at<=?",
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
                """INSERT INTO orders(id,buyer,idem_key,sku,quantity,amount,expires_at,status)
                   VALUES (?,?,?,?,?,?,?,'PENDING_PAYMENT')""",
                (order_id, buyer, key, sku, quantity, product["unit_centavos"]*quantity,
                 self.clock()+self.hold_seconds),
            )
            row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            return 201, self.order_view(row)

    @staticmethod
    def order_view(row):
        return {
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

    @staticmethod
    def queue(db, kind, order_id, key):
        db.execute("INSERT INTO outbox(event_key,kind,order_id) VALUES (?,?,?)", (key, kind, order_id))

    def payment(self, event):
        required = ("eventId", "paymentId", "orderId", "currency")
        if any(not isinstance(event.get(key), str) or not event[key] or len(event[key]) > 128
               for key in required) or not positive_integer(event.get("amountCentavos")):
            raise Problem(400, "Invalid payment fixture")
        if event.get("type") != "payment.paid":
            raise Problem(400, "Only the payment.paid fixture is supported")
        event_id, payment_id, order_id, currency = (event[key] for key in required)
        with self.transaction() as db:
            self.release_expired(db)
            if db.execute("SELECT 1 FROM payment_events WHERE event_id=?", (event_id,)).fetchone():
                return {"result": "DUPLICATE"}
            if db.execute("SELECT 1 FROM payment_events WHERE payment_id=?", (payment_id,)).fetchone():
                return {"result": "DUPLICATE"}
            row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            if not row:
                raise Problem(404, "Order not found")
            verified = (row["status"] == "PENDING_PAYMENT" and currency == "PHP"
                        and event["amountCentavos"] == row["amount"])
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
                db.execute("UPDATE orders SET status='CONFIRMED' WHERE id=?", (order_id,))
                self.queue(db, "PaymentVerified.v1", order_id, f"verified:{order_id}")
            else:
                reason = "Hold expired before payment" if row["status"] != "PENDING_PAYMENT" else f"Amount/currency mismatch (got {event['amountCentavos']} {currency}, expected {row['amount']} PHP)"
                db.execute(
                    "INSERT OR IGNORE INTO exceptions (id, order_id, payment_id, reason, status, created_at) VALUES (?,?,?,?,'OPEN',?)",
                    (f"EXC-{str(uuid4())[:8].upper()}", order_id, payment_id, reason, self.clock()),
                )
            return {"result": result}

    def shipment(self, event):
        order_id = event.get("orderId")
        sequence = event.get("sequence")
        status = event.get("status")
        if not isinstance(order_id, str) or not positive_integer(sequence) or status not in ("SHIPPED", "DELIVERED"):
            raise Problem(400, "Invalid shipment fixture")
        with self.transaction() as db:
            row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            if not row:
                raise Problem(404, "Order not found")
            if row["status"] != "CONFIRMED":
                raise Problem(409, "Order has not been released")
            if sequence <= row["shipment_sequence"] or row["shipment_status"] == "DELIVERED":
                return {"result": "IGNORED"}
            db.execute("UPDATE orders SET shipment_status=?, shipment_sequence=? WHERE id=?",
                       (status, sequence, order_id))
            self.queue(db, "ShipmentStatusUpdated.v1", order_id, f"shipment:{order_id}:{sequence}")
            return {"result": "ACCEPTED"}

    def drain(self, *, broker_available=True, notification_available=True, limit=100):
        """Process durable events through a local worker with simulated outages."""
        if not broker_available:
            return 0
        processed = 0
        for _ in range(limit):
            with self.transaction() as db:
                event = db.execute("SELECT * FROM outbox WHERE delivered=0 ORDER BY id LIMIT 1").fetchone()
                if not event:
                    break
                key, order_id, kind = event["event_key"], event["order_id"], event["kind"]
                db.execute("UPDATE outbox SET attempts=attempts+1 WHERE id=?", (event["id"],))
                if kind == "PaymentVerified.v1":
                    self.queue(db, "OrderConfirmed.v1", order_id, f"confirmed:{order_id}")
                else:
                    if not notification_available:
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

        def buyer(self):
            auth = self.headers.get("Authorization", "")
            buyer = BUYERS.get(auth.removeprefix("Bearer ")) if auth.startswith("Bearer ") else None
            if not buyer:
                raise Problem(401, "Fixture bearer token required")
            return buyer

        def actor(self):
            role = self.headers.get("X-ShopNest-Role", "BUYER").upper()
            actor_id = self.headers.get("X-ShopNest-Actor", "alex")
            return role, actor_id

        def route(self):
            path = urlsplit(self.path).path
            if self.command == "GET" and path == "/health":
                return 200, {"status": "ok"}
            if self.command == "GET" and path == "/v1/catalog":
                with closing(app.connect()) as db:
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
                return 200, app.shipment({"orderId": order_id, "status": status, "sequence": seq})
            if self.command == "GET" and path.startswith("/v1/orders/"):
                return 200, app.order(self.buyer(), path.removeprefix("/v1/orders/"))
            if self.command == "POST" and path == "/v1/payments/simulate-checkout":
                payload = self.read_body(False)
                order_id = payload.get("orderId")
                mode = payload.get("mode", "EXACT")
                with app.transaction() as db:
                    row = db.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
                    if not row:
                        raise Problem(404, "Order not found")
                    if mode == "EXPIRE_FIRST":
                        db.execute("UPDATE inventory SET available=available+? WHERE sku=?", (row["quantity"], row["sku"]))
                        db.execute("UPDATE orders SET status='EXPIRED' WHERE id=?", (order_id,))
                    amount = row["amount"] if mode != "WRONG_AMOUNT" else max(100, row["amount"] - 5000)
                event_payload = {
                    "eventId": f"evt-{str(uuid4())[:8]}",
                    "paymentId": f"pay-{str(uuid4())[:8]}",
                    "orderId": order_id,
                    "amountCentavos": amount,
                    "currency": "PHP",
                }
                return 200, app.payment(event_payload)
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
                with closing(app.connect()) as db:
                    return 200, ext.get_finance_ledger(db)
            if self.command == "POST" and path == "/v1/finance/settlements":
                _, actor_id = self.actor()
                payload = self.read_body(False)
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
            if self.command == "POST" and path == "/v1/fault-lab/broker-toggle":
                payload = self.read_body(False)
                app.broker_down = bool(payload.get("down", not getattr(app, "broker_down", False)))
                if not app.broker_down:
                    app.drain()
                return 200, {"brokerDown": app.broker_down}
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
                if candidate.is_file() and str(candidate).startswith(str(dist_root.resolve())):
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
            except Problem as error:
                status, payload = error.status, {"error": str(error)}
            self.send_json(status, payload)

        do_GET = do_POST = do_PATCH = handle_route

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def main():
    import os

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["serve", "drain"])
    parser.add_argument("--db", default=DEFAULT_DB)
    parser.add_argument("--port", type=int, default=8080)
    args = parser.parse_args()
    app = ShopNest(args.db)
    if args.command == "drain":
        print(f"Processed events: {app.drain()}")
        return
    secret = os.environ.get("SHOPNEST_FIXTURE_SECRET")
    if not secret:
        parser.error("Set SHOPNEST_FIXTURE_SECRET to a local fixture value")
    with http_server(app, secret.encode(), args.port) as server:
        print(f"ShopNest local POC listening on http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
