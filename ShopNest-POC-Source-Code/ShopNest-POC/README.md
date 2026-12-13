# ShopNest demonstration guide

Use the [root quick start](../../README.md) from a clean checkout. All instructions below run in this directory. Keep the demo on loopback. The account picker intentionally exposes seven public fixture identities. Never enter real payment or personal data.

## Show one order from checkout to payout

1. Open **Shop** as Alex Reyes. Buy the last Batangas Barako Roast for ₱1,000.00. The checkout reserves one unit for 120 seconds. Close it to resume from **My orders**, or pay through the GCash simulator. The countdown tracks the server deadline. An expired reservation releases stock.
2. Open **Seller** as Kape & Cacao Co. Only confirmed orders enter the fulfillment list. The frozen gross is ₱1,000.00, commission ₱100.00 and seller share ₱900.00. Dispatch the order and mark it delivered. Switch to Habi & Leather Studio to check seller isolation.
3. Open **Shop** again. **My orders** shows payment and delivery progress separately, a provider reference and notification count. Use **Report an issue** to open an Operations case. Sam Cruz has a separate history.
4. Open **Operations** as Marco Santos. Search by order, SKU, buyer, payment, batch or payout reference. Review the exception queue, record a resolution and inspect recent delivery attempts. Closing a case records the decision. It never authorizes fulfillment or issues a real refund.
5. Open **Finance** as Elena Lim. Reconcile gross against commission and seller share. Request the seller payout. Switch the account picker to Rafael Tan and approve. Check the simulated payout reference in Finance, Operations and Seller. The requester cannot approve the same batch.
6. On a separate unbatched sale, request a commission correction with a unique reference, signed change to seller share and reason. A second officer approves before batching. The view applies the opposite change to commission. Original ledger amounts remain unchanged. Adjustments are limited to the existing gross and a positive seller balance.

## Demonstrate exceptions

- On a different product open **Test payment scenarios** at checkout. A wrong amount or payment after expiry creates a persistent review without granting fulfillment. Review details stay available in Operations.
- TC02 in the fault lab requires exactly one available SN-001. It creates a real fixture reservation for the winning buyer. Run this before buying that SKU, then resume the winner's checkout or let the hold expire.
- TC04 submits an invalid signature. TC06 pauses the outbox relay. TC07 pauses notification delivery. Pause one, complete another purchase, inspect the events and restore the control. In Compose a payment can be verified while Order waits for the broker. The local SQLite profile confirms synchronously and queues downstream work.
- The local server automatically retries pending work. Use `python -B shopnest.py drain --db classroom.sqlite3` for a manual pass on that database. Set `--hold-seconds 30` when starting the server for a shorter demonstration.

## Run checks

```sh
python -B test_shopnest.py
uv run --no-project --with pyyaml --with jsonschema python -B verify_contracts.py
cd frontend
npm ci
npm run lint
npm run build
```

The standard-library suite uses temporary databases and loopback HTTP. The optional contract check validates actual checkout and event examples against the YAML schemas. The frontend uses React, TypeScript, Tailwind, Vite, Radix Dialog, Lucide and local fonts. Use `npm run dev` alongside a backend on 8080. The build replaces the committed static assets in `web/dist`. Five photos come from the repository's original Unsplash catalog URLs. The textile example uses [Rick Rothenberg's woven fabric photograph](https://unsplash.com/photos/folded-fabric-with-woven-geometric-pattern-d7JJ9AP6s74). Images illustrate fictional listings.

### Isolated Compose acceptance run

Run from the application directory. The script requires a fresh test project, consumes test stock and stops and restarts **only** the test RabbitMQ container. Keep the default project separate. Use the same fixture secret setting for startup and verification.

```sh
export SHOPNEST_PORT=18301
docker compose -p shopnest-verify up --build -d
python -B verify_compose.py
docker compose -p shopnest-verify down
```

In PowerShell set `$env:SHOPNEST_PORT="18301"`. If rerunning, remove only disposable test data with `docker compose -p shopnest-verify down -v`. This permanently deletes that test project's volumes.

[Verification record](evidence/README.md) · [Automated results](evidence/results.txt)

### Browser startup regression

With the frontend built, run `uv run --no-project --with playwright playwright install chromium` once if Playwright Chromium is missing. Then run `uv run --no-project --with playwright python -B verify_browser.py`. This uses an isolated database and checks reloading a saved Finance account against an older ledger response, plus navigation when browser storage is blocked.

## Implementation boundaries

- **Section 9** runs four processes from a common Python image, Nginx web and gateway containers, PostgreSQL 16 and RabbitMQ 4. A one-shot initializer creates the database objects. Each domain uses its own database role and schema, with limited cross-schema grants for atomic holds, expiry and reporting. A PostgreSQL transaction advisory lock serializes writes at classroom scale. This is a shared transactional database with explicit grants. Fully independent stores and distributed compensation are future work.
- **Appendix 15.4** uses one Python HTTP process, SQLite, a background worker and simulated event delivery. The earlier single-item demo endpoints remain SQLite-only for compatibility. The default HTTP port is 8080. Compose accepts `SHOPNEST_PORT` and uses a development-only default for `SHOPNEST_FIXTURE_SECRET`. Set an explicit local secret when generating signed fixtures.
- The gateway routes traffic and rate limits requests. The services check bearer tokens and role ownership. Tokens are `fixture-buyer-alex`, `fixture-buyer-sam`, `fixture-seller-kape`, `fixture-seller-habi`, `fixture-ops-1`, `fixture-fin-1` and `fixture-fin-2`. The simulator is a trusted local stub. Signed HTTP tests exercise the separate raw-body HMAC fixture route. The header and payload are specific to this project.
- Order supports one seller SKU per checkout with quantity 1–100. The order ID identifies the hold and correlates its payment, shipment and settlement. The 10% commission rule rounds down to centavos. Money stays in integer centavos. Only one payment can be accepted. The order history prioritizes the accepted payment over earlier mismatches.
- Compose sends persistent messages with publisher confirms. Delivery acknowledgements follow committed consumer changes. The outbox event key and notification primary key deduplicate redelivery. Simulated sink failures are parked in the outbox after ten attempts. Restoring the sink requeues parked records. Order and shipment events drive the notification sink. The classroom profile uses a database-backed retry queue.
- Future phases include multi-seller baskets, real provider reconciliation, live funds movement, production identity and MFA, a separate dead-letter service, migration rehearsal, AWS deployment and recovery/load testing. The documented provider sandbox and approval gates remain open.
