from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import math
from pathlib import Path
import tempfile
from threading import Barrier, Thread
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from shopnest import ShopNest, http_server, sign_fixture

FIXTURE_SECRET = b"local-test-only"


class CheckoutIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.workspace = tempfile.TemporaryDirectory()
        self.addCleanup(self.workspace.cleanup)
        self.now = 1000
        self.db_path = Path(self.workspace.name) / "shopnest-test.sqlite3"
        self.app = ShopNest(self.db_path, clock=lambda: self.now)
        self.server = http_server(self.app, FIXTURE_SECRET, 0)
        self.worker = Thread(target=self.server.serve_forever, kwargs={"poll_interval": .02})
        self.worker.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.worker.join)
        self.addCleanup(self.server.shutdown)

    def request(self, path, data=None, *, buyer=None, key=None, sign=False, valid=True):
        raw = json.dumps(data).encode() if data is not None else None
        headers = {}
        if buyer:
            headers["Authorization"] = f"Bearer fixture-buyer-{buyer}"
        if key:
            headers["Idempotency-Key"] = key
        if sign:
            headers["X-ShopNest-Fixture-Signature"] = sign_fixture(FIXTURE_SECRET, raw) if valid else "invalid-fixture"
        if raw:
            headers["Content-Type"] = "application/json"
        request = Request(f"http://127.0.0.1:{self.server.server_port}{path}", data=raw, headers=headers)
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.load(response)
        except HTTPError as response:
            with response:
                return response.code, json.load(response)

    def checkout(self, buyer="alex", key="checkout-1"):
        return self.request("/v1/orders", {"sku": "SN-001", "quantity": 1}, buyer=buyer, key=key)

    def new_order(self):
        status, order = self.checkout()
        self.assertEqual(status, 201)
        return order["orderId"]

    def read_order(self, order_id, buyer="alex"):
        return self.request(f"/v1/orders/{order_id}", buyer=buyer)

    def pay(self, order_id, event="evt-1", payment="pay-1", amount=100000, valid=True):
        return self.request("/v1/webhooks/paymongo", {
            "type": "payment.paid", "eventId": event, "paymentId": payment,
            "orderId": order_id, "amountCentavos": amount, "currency": "PHP",
        }, sign=True, valid=valid)

    def query(self, sql):
        with closing(self.app.connect()) as db:
            return [tuple(row) for row in db.execute(sql).fetchall()]

    def test_tc01_paid_order_and_idempotent_create(self):
        order_id = self.new_order()
        status, replay = self.checkout()
        self.assertEqual((status, replay["orderId"]), (200, order_id))
        self.assertEqual(self.pay(order_id), (200, {"result": "VERIFIED"}))
        self.assertEqual(self.read_order(order_id)[1]["status"], "CONFIRMED")
        self.assertEqual(self.query("SELECT available FROM inventory"), [(0,)])
        self.assertEqual(self.app.drain(), 2)
        self.assertEqual(self.query("SELECT count(*) FROM ledger"), [(1,)])
        self.assertEqual(self.query("SELECT count(*) FROM notifications"), [(1,)])

    def test_tc02_concurrent_last_unit(self):
        barrier = Barrier(2)

        def race(buyer):
            barrier.wait(timeout=3)
            return self.checkout(buyer=buyer)[0]

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(race, ["alex", "sam"]))
        self.assertEqual(sorted(statuses), [201, 409])
        self.assertEqual(self.query("SELECT available FROM inventory"), [(0,)])

    def test_tc03_event_and_payment_replays(self):
        order_id = self.new_order()
        self.assertEqual(self.pay(order_id)[1]["result"], "VERIFIED")
        self.assertEqual(self.pay(order_id)[1]["result"], "DUPLICATE")
        self.assertEqual(self.pay(order_id, event="evt-2")[1]["result"], "DUPLICATE")
        self.app.drain()
        self.assertEqual(self.query("SELECT count(*) FROM ledger"), [(1,)])
        self.assertEqual(self.query("SELECT count(*) FROM notifications"), [(1,)])

    def test_tc04_signature_and_amount_checks(self):
        order_id = self.new_order()
        self.assertEqual(self.pay(order_id, valid=False)[0], 401)
        self.assertEqual(self.pay(order_id, amount=99900)[1]["result"], "PAYMENT_REVIEW")
        self.assertEqual(self.read_order(order_id)[1]["status"], "PENDING_PAYMENT")
        self.assertEqual(self.query("SELECT count(*) FROM ledger"), [(0,)])
        self.assertEqual(self.query("SELECT count(*) FROM outbox"), [(0,)])

    def test_tc05_late_payment_and_stock_release(self):
        order_id = self.new_order()
        self.now += 121
        self.assertEqual(self.pay(order_id)[1]["result"], "PAYMENT_REVIEW")
        self.assertEqual(self.read_order(order_id)[1]["status"], "EXPIRED")
        self.assertEqual(self.query("SELECT available FROM inventory"), [(1,)])
        self.assertEqual(self.query("SELECT count(*) FROM ledger"), [(0,)])
        self.assertEqual(self.checkout(buyer="sam")[0], 201)

    def test_tc06_outbox_survives_simulated_broker_outage_and_restart(self):
        order_id = self.new_order()
        self.assertEqual(self.pay(order_id)[1]["result"], "VERIFIED")
        self.assertEqual(self.app.drain(broker_available=False), 0)
        self.assertEqual(self.query("SELECT kind, delivered FROM outbox"), [("PaymentVerified.v1", 0)])
        restarted = ShopNest(self.db_path, clock=lambda: self.now)
        self.assertEqual(restarted.drain(), 2)
        self.assertEqual(restarted.drain(), 0)
        self.assertEqual(self.query("SELECT count(*) FROM notifications"), [(1,)])
        self.assertEqual(self.query("SELECT count(*) FROM ledger"), [(1,)])

    def test_tc07_notification_retry_preserves_order(self):
        order_id = self.new_order()
        self.pay(order_id)
        self.assertEqual(self.app.drain(notification_available=False), 1)
        self.assertEqual(self.query("SELECT attempts, delivered FROM outbox WHERE kind='OrderConfirmed.v1'"), [(1, 0)])
        self.assertEqual(self.read_order(order_id)[1]["status"], "CONFIRMED")
        self.assertEqual(self.app.drain(), 1)
        self.assertEqual(self.query("SELECT attempts, delivered FROM outbox WHERE kind='OrderConfirmed.v1'"), [(2, 1)])
        self.assertEqual(self.query("SELECT count(*) FROM notifications"), [(1,)])

    def test_tc08_order_ownership_and_shipment_ordering(self):
        order_id = self.new_order()
        self.assertEqual(self.read_order(order_id, buyer="sam"), (404, {"error": "Order not found"}))
        self.pay(order_id)
        path = "/v1/webhooks/carrier"
        delivered = {"orderId": order_id, "sequence": 2, "status": "DELIVERED"}
        stale = {"orderId": order_id, "sequence": 1, "status": "SHIPPED"}
        self.assertEqual(self.request(path, delivered, sign=True)[1]["result"], "ACCEPTED")
        self.assertEqual(self.request(path, stale, sign=True)[1]["result"], "IGNORED")
        self.assertEqual(self.read_order(order_id)[1]["shipmentStatus"], "DELIVERED")

    def test_tc09_centavo_reconciliation(self):
        order_id = self.new_order()
        self.pay(order_id)
        self.assertEqual(self.query("SELECT gross, commission, seller_payable FROM ledger"),
                         [(100000, 10000, 90000)])

    def test_web_checkout_and_tracking(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        for path, text in [("/", b"Reserve item"), ("/app.js", b"/v1/demo/actions"), ("/app.css", b".timeline")]:
            with urlopen(base + path, timeout=3) as response:
                self.assertIn(text, response.read())
        self.assertEqual(self.request("/v1/demo/catalog")[1]["available"], 1)
        order_id = self.new_order()
        self.assertEqual(self.request("/v1/demo/catalog")[1]["available"], 0)
        path = "/v1/demo/actions"
        data = {"orderId": order_id, "action": "payment"}
        self.assertEqual(self.request(path, data, buyer="sam")[0], 404)
        status, result = self.request(path, data, buyer="alex")
        self.assertEqual((status, result["order"]["status"]), (200, "CONFIRMED"))
        self.assertEqual(self.request(path, data, buyer="alex")[1]["result"], "DUPLICATE")
        for action in ("SHIPPED", "DELIVERED"):
            status, result = self.request(path, {**data, "action": action}, buyer="alex")
            self.assertEqual((status, result["order"]["shipmentStatus"]), (200, action))
        self.assertEqual(self.read_order(order_id)[1]["shipmentStatus"], "DELIVERED")
        self.assertEqual(self.query("SELECT count(*) FROM ledger"), [(1,)])
        self.assertEqual(self.query("SELECT count(*) FROM notifications"), [(3,)])

    def test_local_payment_timing_20_signed_fixtures(self):
        with self.app.transaction() as db:
            db.execute("UPDATE inventory SET available=20")
        measurements = []
        for i in range(20):
            status, order = self.checkout(key=f"timing-{i}")
            self.assertEqual(status, 201)
            start = time.perf_counter()
            status, result = self.pay(order["orderId"], event=f"event-{i}", payment=f"payment-{i}")
            measurements.append((time.perf_counter()-start)*1000)
            self.assertEqual((status, result["result"]), (200, "VERIFIED"))
        p95 = sorted(measurements)[math.ceil(.95 * len(measurements))-1]
        self.assertEqual(len(measurements), 20)
        print(f"Local signed-fixture HTTP round-trip to verified response: n=20, p95={p95:.2f} ms", flush=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
