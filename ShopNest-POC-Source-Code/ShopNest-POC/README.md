# ShopNest checkout proof of concept

Group 1 · BSIT 3-2 · INTE 301 · Deliverable 6

This local prototype includes a browser checkout for one stocked SKU. The backend places the stock hold, verifies the payment fixture, records a fictional 10% commission and seller balance in integer centavos, and persists the order. The browser lets the buyer follow the simulated shipment through delivery. The package also includes signed callback fixtures, a durable SQLite outbox, and integration tests.

## Run the tests

Use Python 3.10 or later. The project uses only the Python standard library. From this directory, run:

```sh
python -m unittest -v
```

The suite starts a loopback HTTP server on an available port, uses a temporary SQLite database for each test, and removes the test databases afterward. Results in `test-evidence.txt` come from a local execution. The timing probe uses 20 signed fixtures and measures local HTTP round-trip through payment verification and commit. It excludes real provider and network latency.

## Run the browser demo

On macOS or Linux, run:

```sh
export SHOPNEST_FIXTURE_SECRET=shopnest-local-demo
python shopnest.py serve
```

On PowerShell, set the variable with `$env:SHOPNEST_FIXTURE_SECRET = "shopnest-local-demo"` and run `python shopnest.py serve`.

Open [localhost:8080](http://localhost:8080) in a browser. Choose Alex or Sam, reserve the item, simulate payment, then simulate dispatch and delivery. The order reference and progress come from the API. The database starts with one unit, so repeating the whole flow requires a fresh database. Stop the server and run `python shopnest.py serve --db shopnest-run-2.sqlite3` to try again. The page clears a saved order reference if it belongs to an earlier database.

## Run the terminal demo

Use a fresh database and run `python demo.py` in another terminal with the same fixture secret.

Process the durable events with `python shopnest.py drain`. Use `--db PATH` on the server and the worker if using a database other than `shopnest.sqlite3`.

| Route | Required fixture inputs |
| --- | --- |
| `POST /v1/orders` | Buyer bearer token, `Idempotency-Key` header, `sku` and `quantity` |
| `GET /v1/orders/{orderId}` | Bearer token belonging to the order owner |
| `POST /v1/webhooks/paymongo` | Signed JSON with type `payment.paid`, event ID, payment ID, order ID, amount in centavos and currency `PHP` |
| `POST /v1/webhooks/carrier` | Signed JSON with order ID, increasing sequence and status `SHIPPED` or `DELIVERED` |
| `GET /v1/demo/catalog` | Browser demo SKU, price, and current stock |
| `POST /v1/demo/actions` | Buyer bearer token, order ID, and demo action `payment`, `SHIPPED`, or `DELIVERED` |

`demo.py` shows the exact fixture JSON fields and signature header. The HMAC format belongs to this prototype. The bearer tokens and fixture secret are for local demonstration.

## Implementation scope

The runnable prototype puts the gateway and domain logic in one Python process and uses SQLite for orders, stock, payment review, ledger, the durable outbox and the notification sink. The web demo triggers a trusted local fixture action; the separate simulated webhook routes exercise signature verification. The browser uses two fictional buyer identities and never receives the fixture signing secret. The report’s four-service deployment, PostgreSQL, RabbitMQ, provider-specific signature protocol and live integrations remain proposed architecture. A provider sandbox run and deployment checks remain necessary before a pilot.

## Files

- `shopnest.py` implements the API, stock reservations, order state, payment verification, ledger, shipment handling and outbox worker.
- `schema.sql` defines the database and seeds one fictional SKU priced at ₱1,000.
- `demo.py` runs an example checkout against the local server.
- `web/` contains the HTML, CSS and JavaScript for browser checkout and tracking.
- `test_shopnest.py` implements TC01–TC09, browser-route integration checks and the timing probe.
- `test-evidence.txt` records the verified local test run and tested source commit.
