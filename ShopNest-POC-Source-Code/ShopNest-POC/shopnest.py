"""Local ShopNest checkout proof of concept. All accounts and providers are fixtures."""
import argparse
from contextlib import closing, contextmanager
import hashlib
import hmac
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import sqlite3
import time
from urllib.parse import urlsplit
from uuid import uuid4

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
            db.executescript(SCHEMA)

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
                db.execute("INSERT INTO ledger VALUES (?,?,?,?,?)",
                           (order_id, payment_id, gross, commission, gross-commission))
                db.execute("UPDATE orders SET status='CONFIRMED' WHERE id=?", (order_id,))
                self.queue(db, "PaymentVerified.v1", order_id, f"verified:{order_id}")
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

        def route(self):
            path = urlsplit(self.path).path
            if self.command == "GET" and path == "/health":
                return 200, {"status": "ok"}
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
            if self.command == "GET" and path.startswith("/v1/orders/"):
                return 200, app.order(self.buyer(), path.removeprefix("/v1/orders/"))
            if self.command == "POST" and path == "/v1/webhooks/paymongo":
                return 200, app.payment(self.read_body(True))
            if self.command == "POST" and path == "/v1/webhooks/carrier":
                return 200, app.shipment(self.read_body(True))
            raise Problem(404, "Route not found")

        def handle_route(self):
            path = urlsplit(self.path).path
            if self.command == "GET" and path in WEB_FILES:
                file, content_type = WEB_FILES[path]
                self.send_body(200, (WEB_ROOT / file).read_bytes(), content_type)
                return
            try:
                status, payload = self.route()
            except Problem as error:
                status, payload = error.status, {"error": str(error)}
            self.send_json(status, payload)

        do_GET = do_POST = handle_route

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
