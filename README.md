# ShopNest · INTE 301

A Philippine marketplace classroom project. Buyers reserve stock, sellers fulfill verified orders, Operations investigates exceptions, and two Finance officers reconcile and release a simulated payout. All accounts, money movements, carrier events and notifications are fictional.

## Run the final project

From the repository root, run the Section 9 Compose profile.

```sh
cd ShopNest-POC-Source-Code/ShopNest-POC
docker compose up --build -d
docker compose ps
```

Open [ShopNest](http://127.0.0.1:8080). The gateway serves the prebuilt React app and routes requests to Inventory, Order and Payment. Notifications consumes events through RabbitMQ. PostgreSQL stores orders and finance records. Run `docker compose down` to stop the stack and retain its named volumes.

For the Appendix 15.4 classroom demo without Docker, run this from the same directory instead. Use a new database filename for a clean last-unit test. The original checked-in database contains earlier demo transactions.

```powershell
$env:SHOPNEST_FIXTURE_SECRET="classroom-demo-only"
python -B shopnest.py serve --db classroom.sqlite3
```

On macOS or Linux, use `SHOPNEST_FIXTURE_SECRET=classroom-demo-only python3 -B shopnest.py serve --db classroom.sqlite3`. Python 3.10+ and its standard library are sufficient. Both profiles use port 8080 by default.

See the [demonstration and verification guide](ShopNest-POC-Source-Code/ShopNest-POC/README.md) for the account walkthrough, fixture tests, broker outage drill, evidence, and limitations. The [API](contracts/openapi-v1.yaml), [events](contracts/asyncapi-v1.yaml), and [proposed architecture](docs/adr.md) describe the interfaces and design decisions.
