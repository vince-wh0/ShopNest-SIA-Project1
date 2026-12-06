"""Run one signed fixture checkout against the local POC server."""
import json
import os
from urllib.request import Request, urlopen
from uuid import uuid4

from shopnest import sign_fixture

BASE_URL = "http://127.0.0.1:8080"
BUYER = {"Authorization": "Bearer fixture-buyer-alex"}


def request(path, *, body=None, headers=None, fixture_secret=None):
    raw = json.dumps(body).encode() if body is not None else None
    request_headers = dict(headers or {})
    if raw is not None:
        request_headers["Content-Type"] = "application/json"
    if fixture_secret is not None:
        request_headers["X-ShopNest-Fixture-Signature"] = sign_fixture(fixture_secret, raw)
    with urlopen(Request(BASE_URL+path, raw, request_headers), timeout=5) as response:
        return json.load(response)


def main():
    secret = os.environ.get("SHOPNEST_FIXTURE_SECRET")
    if not secret:
        raise SystemExit("Set SHOPNEST_FIXTURE_SECRET to the server's local fixture value")
    order = request("/v1/orders", body={"sku": "SN-001", "quantity": 1},
                    headers={**BUYER, "Idempotency-Key": str(uuid4())})
    event = {"type": "payment.paid", "eventId": str(uuid4()), "paymentId": str(uuid4()),
             "orderId": order["orderId"], "amountCentavos": order["amountCentavos"], "currency": "PHP"}
    print("Payment result:", request("/v1/webhooks/paymongo", body=event, fixture_secret=secret.encode()))
    print("Order:", request(f"/v1/orders/{order['orderId']}", headers=BUYER))


if __name__ == "__main__":
    main()
