"""PostgreSQL adapter for the Compose profile. Local mode needs no external packages."""
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

DOMAINS = {
    "inventory": ("inventory",),
    "order": ("orders", "users", "outbox", "lab"),
    "payment": ("payment_events", "ledger", "exceptions", "settlements", "adjustments"),
    "notifications": ("notifications",),
}


def dialect(query):
    if "INSERT OR IGNORE INTO" in query:
        query = query.replace("INSERT OR IGNORE INTO", "INSERT INTO") + " ON CONFLICT DO NOTHING"
    return query.replace("?", "%s")


class Connection(psycopg.Connection):
    def execute(self, query, params=None, **kwargs):
        return super().execute(dialect(query), params, **kwargs)

    def executemany(self, query, rows):
        with self.cursor() as cursor:
            cursor.executemany(dialect(query), rows)


def connect(url):
    return Connection.connect(url, row_factory=dict_row, connect_timeout=4)


def initialize(url):
    with psycopg.connect(url) as db:
        if db.execute("SELECT to_regclass('ordering.orders')").fetchone()[0]:
            return
        schema = Path(__file__).parents[1].joinpath("schema.sql").read_text()
        schema = schema.replace(" REAL", " DOUBLE PRECISION").replace(" INTEGER", " BIGINT")
        schema = schema.replace("id BIGINT PRIMARY KEY,\n    event_key", "id BIGSERIAL PRIMARY KEY,\n    event_key")
        schema = schema.replace("CREATE VIEW IF NOT EXISTS", "CREATE VIEW").replace("SUM(delta_centavos)", "SUM(delta_centavos)::bigint")
        for statement in schema.split(";"):
            if statement.strip():
                db.execute(dialect(statement))
        db.execute("ALTER TABLE outbox ADD COLUMN published_at DOUBLE PRECISION")
        db.execute("ALTER TABLE outbox ADD COLUMN failed BOOLEAN DEFAULT FALSE")
        for service, tables in DOMAINS.items():
            namespace = "ordering" if service == "order" else service
            db.execute(f"CREATE ROLE {service}_api LOGIN PASSWORD 'fixture'")
            db.execute(f"CREATE SCHEMA {namespace} AUTHORIZATION {service}_api")
            for table in tables:
                db.execute(f"ALTER TABLE {table} SET SCHEMA {namespace}")
                db.execute(f"ALTER TABLE {namespace}.{table} OWNER TO {service}_api")
        db.execute("ALTER VIEW balances SET SCHEMA payment")
        db.execute("ALTER VIEW payment.balances OWNER TO payment_api")
        # Narrow grants for the shared checkout transaction and portal projections.
        db.execute("SET search_path=ordering,inventory,payment,notifications")
        for service in DOMAINS:
            role = service + "_api"
            db.execute(f"ALTER ROLE {role} SET search_path=ordering,inventory,payment,notifications")
            db.execute(f"GRANT USAGE ON SCHEMA ordering, inventory, payment, notifications TO {role}")
            db.execute(f"GRANT SELECT ON orders, outbox, lab TO {role}")
        db.execute("GRANT SELECT ON balances, inventory, payment_events, ledger, exceptions, settlements, notifications TO order_api")
        db.execute("GRANT SELECT ON inventory, ledger TO payment_api, inventory_api")
        db.execute("GRANT UPDATE(available) ON inventory TO order_api, payment_api")
        db.execute("GRANT UPDATE(status, expires_at) ON orders TO payment_api, inventory_api")
        db.execute("GRANT INSERT, UPDATE(status, resolved_by, resolution_note) ON exceptions TO order_api")
        db.execute("GRANT INSERT ON outbox TO payment_api")
        db.execute("GRANT USAGE ON SEQUENCE outbox_id_seq TO payment_api")
        db.execute("GRANT UPDATE(attempts, delivered, published_at, failed) ON outbox TO payment_api, notifications_api")


if __name__ == "__main__":
    initialize(os.environ["SHOPNEST_POSTGRES"])
