"""Optional contract checks. Run with uv run --with pyyaml --with jsonschema verify_contracts.py."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import yaml
from jsonschema import validate, FormatChecker

from shopnest import ShopNest

contracts = Path(__file__).resolve().parents[2] / "contracts"
api = yaml.safe_load((contracts / "openapi-v1.yaml").read_text())
events = yaml.safe_load((contracts / "asyncapi-v1.yaml").read_text())
schemas = {m["name"]: m["payload"] for m in events["components"]["messages"].values()}
with TemporaryDirectory() as temp:
    app = ShopNest(Path(temp) / "fixture.sqlite3")
    body = {"sku": "SN-001", "quantity": 1}
    validate(body, api["paths"]["/v1/orders"]["post"]["requestBody"]["content"]["application/json"]["schema"])
    _, order = app.checkout("alex", "contract", **body)
    validate(order, api["components"]["schemas"]["Checkout"], format_checker=FormatChecker())
    payment = {"type": "payment.paid", "orderId": order["orderId"], "eventId": "event-id",
               "paymentId": "payment-id", "amountCentavos": order["amountCentavos"], "currency": "PHP"}
    validate(payment, api["components"]["schemas"]["PaymentFixture"])
    app.payment(payment)
    app.drain()
    app.shipment({"orderId": order["orderId"], "sequence": 1, "status": "SHIPPED"})
    with app.transaction() as db:
        rows = db.execute("SELECT kind,payload FROM outbox").fetchall()
        assert {r["kind"] for r in rows} == set(schemas)
        for row in rows:
            validate(json.loads(row["payload"]), schemas[row["kind"]], format_checker=FormatChecker())
            print("PASS", row["kind"])
print("PASS checkout and payment fixture")
