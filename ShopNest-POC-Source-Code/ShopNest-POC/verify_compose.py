"""Run against a dedicated, freshly started Compose test project only."""
from concurrent.futures import ThreadPoolExecutor
import json
import os
import subprocess
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from shopnest import sign_fixture

PROJECT = "shopnest-verify"
BASE = "http://127.0.0.1:" + os.getenv("SHOPNEST_PORT", "18301")
SECRET = os.getenv("SHOPNEST_FIXTURE_SECRET", "local-fixture-only").encode()


def call(path, body=None, actor="buyer-alex", key=None, signed=False, status=200, method=None):
    headers = {"Authorization": f"Bearer fixture-{actor}", "Content-Type": "application/json"}
    raw = None if body is None else json.dumps(body).encode()
    if key:
        headers["Idempotency-Key"] = key
    if signed:
        headers["X-ShopNest-Fixture-Signature"] = sign_fixture(SECRET, raw)
    try:
        response = urlopen(Request(BASE+"/v1/"+path, raw, headers, method=method), timeout=6)
    except HTTPError as error:
        response = error
    with response:
        result = response.read()
        assert response.status == status, (path, response.status, result[:150])
        return json.loads(result)


def wait_for(check):
    for _ in range(90):
        if check():
            return
        time.sleep(.5)
    raise RuntimeError("Timed out waiting for event delivery")


def broker(command):
    subprocess.run(["docker", "compose", "-p", PROJECT, command, "rabbitmq"], check=True)


def main():
    assert len(call("catalog")["items"]) == 6
    assert not call("ops/overview", actor="ops-1")["orders"], "Use a fresh test stack"
    listing = {"sku": "SN-001", "quantity": 1}

    def race(actor):
        try:
            return call("orders", listing, actor, key="last", status=201)
        except AssertionError as err:
            assert err.args[0][1] == 409, err
            return None

    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(race, ("buyer-alex", "buyer-sam")))
    assert results.count(None) == 1
    winner = 1-results.index(None)
    buyer = ("buyer-alex", "buyer-sam")[winner]
    order = results[winner]["orderId"]
    path = f"orders/{order}"
    assert call("orders", listing, buyer, key="last")["orderId"] == order
    call(path, actor=("buyer-sam", "buyer-alex")[winner], status=404)
    event = {"type": "payment.paid", "orderId": order, "eventId": "evt", "paymentId": "pay",
             "currency": "PHP", "amountCentavos": 100000}
    call("webhooks/paymongo", event, status=401)
    print("PASS last-unit race, idempotency, ownership and signature rejection")
    call("fault-lab/sink-toggle", {"down": True}, "ops-1")
    broker("stop")
    try:
        assert call("webhooks/paymongo", event, signed=True)["result"] == "VERIFIED"
        assert call("webhooks/paymongo", event, signed=True)["result"] == "DUPLICATE"
        assert call(path, actor=buyer)["status"] == "PENDING_PAYMENT"
        assert call("ops/overview", actor="ops-1")["outbox"][0]["delivered"] == 0
    finally:
        broker("start")
    overview = lambda: call("ops/overview", actor="ops-1")
    wait_for(lambda: any(e["kind"] == "OrderConfirmed.v1" and e["attempts"] for e in overview()["outbox"]))
    assert call(path, actor=buyer)["status"] == "CONFIRMED"
    assert not overview()["notifications"]
    call("fault-lab/sink-toggle", {"down": False}, "ops-1")
    wait_for(lambda: len(overview()["notifications"]) == 1)
    print("PASS stopped RabbitMQ, replay, asynchronous confirmation and sink retry")
    call(path+"/dispatch", {"status": "SHIPPED"}, "seller-habi", status=404)
    call(path+"/dispatch", {"status": "SHIPPED"}, "seller-kape")
    call(path+"/dispatch", {"status": "DELIVERED"}, "seller-kape")
    wait_for(lambda: len(overview()["notifications"]) == 3)
    entries = call("finance/ledger", actor="fin-1")["entries"]
    assert len(entries) == 1 and entries[0]["seller_payable"] == 90000 and entries[0]["commission"] == 10000
    adjustment = call("finance/adjustments", {"orderId": order, "reason": "Fixture correction",
                      "reference": "ADJ-test", "deltaCentavos": 100}, "fin-1", status=201)
    correction = f"finance/adjustments/{adjustment['id']}/approve"
    call(correction, {}, "fin-1", status=403)
    call(correction, {}, "fin-2")
    batch = call("finance/settlements", {"sellerId": "seller-kape"}, "fin-1", status=201)
    assert batch["totalCentavos"] == 90100
    approve = f"finance/settlements/{batch['id']}/approve"
    call(approve, {}, "fin-1", status=403)
    assert call(approve, {}, "fin-2")["providerRef"] == call(approve, {}, "fin-2")["providerRef"]
    assert call(path, actor="seller-kape")["payoutStatus"] == "DISBURSED"
    for mode in ("EXPIRE_FIRST", "WRONG_AMOUNT"):
        item = call("orders", {"sku": "SN-002", "quantity": 1}, key=mode, status=201)
        assert call("payments/simulate-checkout", {"orderId": item["orderId"], "mode": mode})["result"] == "PAYMENT_REVIEW"
    assert len(overview()["exceptions"]) == 2
    assert len(call("finance/ledger", actor="fin-1")["entries"]) == 1
    print("PASS delivery, ledger, adjustments, dual approval, expiry and mismatch review")

    measurements = []
    for i in range(20):
        sample = call("orders", {"sku": "SN-006", "quantity": 1}, key=f"timing-{i}", status=201)
        fixture = {**event, "orderId": sample["orderId"], "eventId": f"evt-{i}",
                   "paymentId": f"pay-{i}", "amountCentavos": sample["amountCentavos"]}
        start = time.perf_counter()
        assert call("webhooks/paymongo", fixture, signed=True)["result"] == "VERIFIED"
        measurements.append((time.perf_counter() - start) * 1000)
    wait_for(lambda: sum(o["status"] == "CONFIRMED" and o["notices"] == 1
                         for o in overview()["orders"] if o["sku"] == "SN-006") == 20)
    p95 = sorted(measurements)[18]
    assert p95 < 60000
    print(f"PASS Compose fixture HTTP round-trip to verified response, n=20, p95={p95:.2f} ms")


if __name__ == "__main__":
    main()
