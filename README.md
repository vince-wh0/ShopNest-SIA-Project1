# ShopNest — Systems Integration and Architecture (INTE 301)

ShopNest is an online marketplace Proof of Concept (POC) connecting local Philippine buyers with small retailers. It replaces fragmented manual workflows (Excel stock sheets, manual GCash verification, chat-based tracking, and spreadsheet payouts) with a synchronized, event-driven architecture.

## Architecture & Portals

The application is built on a **zero-dependency Python + SQLite** transactional core (`ShopNest-POC-Source-Code/ShopNest-POC/`) and a **React + TypeScript + Tailwind CSS** frontend (`frontend/`, compiled into `web/dist/`):

- **Buyer Storefront**: Curated local catalog, atomic stock reservation with hold-expiry countdown, interactive PayMongo-style hosted checkout simulator, and unified order timeline.
- **Seller Hub**: Centralized stock & pricing editor, verified-only fulfillment queue (`BR-02`), and carrier dispatch/delivery progression.
- **Operations Console & Fault Lab**: Unified order trace, `PAYMENT_REVIEW` exception queue, and live SIA resilience probes (`TC02` last-unit concurrency race, `TC04` invalid webhook signature, `TC06` broker outage & outbox recovery).
- **Finance Ledger**: Immutable integer-centavo ledger (`BR-04`) and dual-approval seller settlement workflow (`BR-03`).

## Quick Start

```powershell
cd ShopNest-POC-Source-Code\ShopNest-POC
$env:SHOPNEST_FIXTURE_SECRET="dev-secret"
python shopnest.py serve --port 8080
```

Open `http://127.0.0.1:8080` in your browser and use the top-right account switcher to move between **Buyer**, **Seller**, **Operations**, and **Finance** roles.

## Frontend Development (Optional)

```powershell
cd ShopNest-POC-Source-Code\ShopNest-POC\frontend
npm.cmd install
npm.cmd run build   # Outputs static bundle to ../web/dist/
npm.cmd run dev     # Starts Vite dev server with /v1 proxy to :8080
```

## Environment Variables

- `SHOPNEST_FIXTURE_SECRET` — Required HMAC-SHA256 signing secret for local webhook fixture verification.

## Running Tests

```powershell
cd ShopNest-POC-Source-Code\ShopNest-POC
python test_shopnest.py
```

Covers `TC01–TC09`, web checkout/tracking, and the 20-request signed-fixture timing probe.
