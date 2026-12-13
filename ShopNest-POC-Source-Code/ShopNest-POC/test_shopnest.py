from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import math
import re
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

    def request(self, path, data=None, *, buyer=None, key=None, sign=False, valid=True, token=None, method=None):
        raw = json.dumps(data).encode() if data is not None else None
        headers = {}
        if buyer:
            headers["Authorization"] = f"Bearer fixture-buyer-{buyer}"
        if token:
            headers["Authorization"] = f"Bearer fixture-{token}"
        if key:
            headers["Idempotency-Key"] = key
        if sign:
            headers["X-ShopNest-Fixture-Signature"] = sign_fixture(FIXTURE_SECRET, raw) if valid else "invalid-fixture"
        if raw:
            headers["Content-Type"] = "application/json"
        request = Request(f"http://127.0.0.1:{self.server.server_port}{path}", data=raw, headers=headers, method=method)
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

    def test_portal_access_and_ownership(self):
        order = self.new_order()
        self.assertEqual(self.request("/v1/orders")[0], 401)
        self.assertEqual(self.request("/v1/finance/ledger", buyer="alex")[0], 403)
        self.assertEqual(self.request("/v1/ops/overview", token="seller-kape")[0], 403)
        self.assertEqual(self.request("/v1/fault-lab/drain", {}, buyer="alex")[0], 403)
        self.assertEqual(self.request("/v1/orders", buyer="sam")[1]["orders"], [])
        path = f"/v1/orders/{order}"
        self.assertEqual(self.request(path, token="seller-habi")[0], 404)
        self.assertEqual(self.request(path, token="seller-kape")[0], 200)
        simulate = "/v1/payments/simulate-checkout"
        self.assertEqual(self.request(simulate, {"orderId": order}, buyer="sam")[0], 404)
        dispatch = path + "/dispatch"
        body = {"status": "SHIPPED"}
        self.assertEqual(self.request(dispatch, body, token="seller-kape")[0], 409)
        self.pay(order)
        self.assertEqual(self.request(dispatch, body, token="seller-habi")[0], 404)
        self.assertEqual(self.request(dispatch, body, buyer="alex")[0], 403)
        self.assertEqual(self.request(dispatch, body, token="seller-kape")[0], 200)

    def test_simulator_does_not_release_stock_twice(self):
        order = self.new_order()
        body = {"orderId": order, "mode": "EXPIRE_FIRST"}
        path = "/v1/payments/simulate-checkout"
        self.assertEqual(self.request(path, body, buyer="alex")[1]["result"], "PAYMENT_REVIEW")
        self.assertEqual(self.request(path, body, buyer="alex")[0], 409)
        self.assertEqual(self.query("SELECT available FROM inventory WHERE sku='SN-001'"), [(1,)])
        self.assertEqual(self.query("SELECT count(*) FROM exceptions"), [(1,)])

    def test_payment_review_and_distinct_attempts(self):
        order = self.new_order()
        self.pay(order, amount=99000)
        self.assertEqual(self.request("/v1/orders", buyer="alex")[1]["orders"][0]["paymentResult"], "PAYMENT_REVIEW")
        self.assertEqual(self.request("/v1/payments/simulate-checkout", {"orderId": order}, buyer="alex")[0], 409)
        self.pay(order, "evt-2", "pay-2")
        items = self.request("/v1/orders", buyer="alex")[1]["orders"]
        self.assertEqual([(i["paymentResult"], i["paymentId"]) for i in items], [("VERIFIED", "pay-2")])
        self.assertEqual(len(self.request("/v1/ops/overview", token="ops-1")[1]["exceptions"]), 1)

    def test_frozen_price_and_dual_approval(self):
        status, order = self.checkout()
        self.assertIn(order["orderId"], order["checkoutUrl"])
        self.assertEqual(self.request("/v1/orders", {"sku": "SN-001", "quantity": 2}, buyer="alex", key="checkout-1")[0], 409)
        path = "/v1/seller/listings/SN-001"
        patch = {"unitCentavos": 121000}
        self.assertEqual(self.request(path, patch, token="seller-habi", method="PATCH")[0], 403)
        self.assertEqual(self.request(path, patch, token="seller-kape", method="PATCH")[0], 200)
        self.assertEqual(self.pay(order["orderId"])[1]["result"], "VERIFIED")
        path = "/v1/finance/settlements"
        body = {"sellerId": "seller-kape"}
        status, batch = self.request(path, body, token="fin-1")
        self.assertEqual((status, batch["totalCentavos"]), (201, 90000))
        self.assertEqual(self.request(path, body, token="fin-1")[0], 400)
        approve = f"{path}/{batch['id']}/approve"
        self.assertEqual(self.request(approve, {}, token="fin-1")[0], 403)
        receipt = self.request(approve, {}, token="fin-2")
        self.assertTrue(receipt[1]["providerRef"])
        self.assertEqual(self.request(approve, {}, token="fin-2"), receipt)
        self.assertEqual(self.request("/v1/orders", token="seller-kape")[1]["orders"][0]["payoutStatus"], "DISBURSED")

    def test_fault_lab_preserves_notification(self):
        order = self.new_order()
        self.request("/v1/fault-lab/broker-toggle", {"down": True}, token="ops-1")
        self.pay(order)
        self.assertEqual(self.app.drain(), 0)
        self.request("/v1/fault-lab/sink-toggle", {"down": True}, token="ops-1")
        self.request("/v1/fault-lab/broker-toggle", {"down": False}, token="ops-1")
        self.assertEqual(self.query("SELECT count(*) FROM notifications"), [(0,)])
        self.request("/v1/fault-lab/sink-toggle", {"down": False}, token="ops-1")
        self.assertEqual(self.query("SELECT count(*) FROM notifications"), [(1,)])
        payload = json.loads(self.query("SELECT payload FROM outbox WHERE kind='PaymentVerified.v1'")[0][0])
        self.assertEqual(payload["data"]["amountMinor"], 100000)
        self.assertEqual(payload["correlationId"], order)

    def test_adjustment_approval_preserves_ledger(self):
        order = self.new_order()
        self.pay(order)
        path = "/v1/finance/adjustments"
        body = {"orderId": order, "deltaCentavos": 1000, "reason": "Fee correction", "reference": "REV-A"}
        self.assertEqual(self.request(path, body, buyer="alex")[0], 403)
        status, review = self.request(path, body, token="fin-1")
        self.assertEqual(status, 201)
        self.assertEqual(self.request(path, body, token="fin-1")[1]["id"], review["id"])
        batch = "/v1/finance/settlements"
        self.assertEqual(self.request(batch, {"sellerId":"seller-kape"}, token="fin-1")[0], 400)
        approve = path + "/" + review["id"] + "/approve"
        self.assertEqual(self.request(approve, {}, token="fin-1")[0], 403)
        self.assertEqual(self.request(approve, {}, token="fin-2")[0], 200)
        self.assertEqual(self.request(approve, {}, token="fin-2")[0], 200)
        self.assertEqual(self.query("SELECT gross,commission,seller_payable FROM ledger"), [(100000,10000,90000)])
        self.assertEqual(self.request(batch, {"sellerId":"seller-kape"}, token="fin-1")[1]["totalCentavos"], 91000)
        self.assertEqual(self.request(path, {**body, "reference":"REV-B"}, token="fin-1")[0], 400)

    def test_dispute_and_review_are_scoped(self):
        order = self.new_order()
        path = f"/v1/orders/{order}/disputes"
        self.assertEqual(self.request(path, {"reason":"Wrong product"}, buyer="sam")[0], 404)
        status, case = self.request(path, {"reason":"Wrong product"}, buyer="alex")
        self.assertEqual(status, 201)
        resolve = "/v1/ops/exceptions/" + case["id"] + "/resolve"
        self.assertEqual(self.request(resolve, {"note":"Contacted seller"}, token="fin-1")[0], 403)
        self.assertEqual(self.request(resolve, {"note":"Contacted seller"}, token="ops-1")[0], 200)
        self.assertEqual(self.read_order(order)[1]["dispute"], "RESOLVED")
        self.assertEqual(self.read_order(order)[1]["status"], "PENDING_PAYMENT")

    def test_stale_stock_and_currency_mismatch(self):
        order = self.new_order()
        status, _ = self.request("/v1/seller/listings/SN-001",
                                 {"available": 1, "expectedAvailable": 1, "unitCentavos": 500},
                                 token="seller-kape", method="PATCH")
        self.assertEqual(status, 400)
        self.assertEqual(self.query("SELECT available FROM inventory WHERE sku='SN-001'"), [(0,)])
        event = {"type":"payment.paid", "orderId":order, "paymentId":"provider-01",
                 "eventId":"event-01", "amountCentavos":100000, "currency":"USD"}
        self.assertEqual(self.request("/v1/webhooks/paymongo", event, sign=True)[1]["result"], "PAYMENT_REVIEW")
        self.assertEqual(self.query("SELECT count(*) FROM ledger"), [(0,)])
        self.assertEqual(self.read_order(order)[1]["paymentResult"], "PAYMENT_REVIEW")

    def test_paid_reservation_cannot_be_expired_by_simulator(self):
        order = self.new_order()
        self.assertEqual(self.request("/v1/payments/simulate-checkout",
                                     {"orderId":order, "mode":"EXACT"}, buyer="alex")[1]["result"], "VERIFIED")
        self.assertEqual(self.request("/v1/payments/simulate-checkout",
                                     {"orderId":order, "mode":"EXPIRE_FIRST"}, buyer="alex")[0], 409)
        self.assertEqual(self.read_order(order)[1]["status"], "CONFIRMED")
        self.assertEqual(self.query("SELECT available FROM inventory WHERE sku='SN-001'"), [(0,)])
        self.assertEqual(self.request("/v1/orders", token="seller-habi")[1]["orders"], [])

    def test_web_checkout_and_tracking(self):
        base = f"http://127.0.0.1:{self.server.server_port}"
        with urlopen(base + "/", timeout=3) as response:
            html = response.read().decode()
        self.assertIn('id="root"', html)
        self.assertIn('Reload ShopNest', html)
        catalog = self.request("/v1/catalog")[1]["items"]
        self.assertEqual(len(catalog), 6)
        for item in catalog:
            self.assertTrue(item["imageUrl"].startswith("/products/"))
            with urlopen(base + item["imageUrl"], timeout=3) as image:
                self.assertEqual(image.headers.get_content_type(), "image/jpeg")
        assets = re.findall(r'(?:src|href)="(/assets/[^"]+\.(?:js|css))"', html)
        self.assertTrue(any(path.endswith(".js") for path in assets))
        for asset in assets:
            with urlopen(base + asset, timeout=3) as response:
                if asset.endswith(".js"):
                    self.assertIn(response.headers.get_content_type(), ("text/javascript", "application/javascript"))
                self.assertTrue(response.read())
        for path, text in [("/app.js", b"/v1/demo/actions"), ("/app.css", b".timeline")]:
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
