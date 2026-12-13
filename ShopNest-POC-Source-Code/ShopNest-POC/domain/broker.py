"""Durable outbox relay and idempotent consumers for the Compose profile."""
import json
import os
import time
import traceback

import pika

ROUTES = {
    "PaymentVerified.v1": "shopnest.payment.verified.v1",
    "OrderConfirmed.v1": "shopnest.order.confirmed.v1",
    "ShipmentStatusUpdated.v1": "shopnest.shipment.status.updated.v1",
}


def publish(app, channel, service):
    match = "=" if service == "payment" else "<>"
    with app.transaction() as db:
        if db.execute("SELECT broker_down FROM lab").fetchone()["broker_down"]:
            return
        rows = db.execute(f"""SELECT * FROM outbox WHERE delivered=0 AND NOT failed
                           AND kind {match} 'PaymentVerified.v1'
                           AND (published_at IS NULL OR published_at<?) ORDER BY id LIMIT 25""",
                          (time.time()-60,)).fetchall()
    # Never hold a database transaction open across a broker call.
    for row in rows:
        channel.basic_publish(exchange="", routing_key=ROUTES[row["kind"]], mandatory=True,
                              body=row["payload"], properties=pika.BasicProperties(
                                  delivery_mode=2, content_type="application/json", message_id=row["event_key"]))
        with app.transaction() as db:
            db.execute("UPDATE outbox SET published_at=? WHERE id=?", (time.time(), row["id"]))


def consume(app, route, body):
    message = json.loads(body)
    key = message["eventId"]
    with app.transaction() as db:
        row = db.execute("SELECT * FROM outbox WHERE event_key=?", (key,)).fetchone()
        if not row or row["delivered"] or row["failed"]:
            return True
        if ROUTES[row["kind"]] != route or message != json.loads(row["payload"]):
            raise ValueError("Envelope did not match the durable outbox")
        lab = db.execute("SELECT * FROM lab").fetchone()
        if lab["broker_down"]:
            return False
        order_id = row["order_id"]
        db.execute("UPDATE outbox SET attempts=attempts+1 WHERE id=?", (row["id"],))
        if row["kind"] == "PaymentVerified.v1":
            updated = db.execute("""UPDATE orders SET status='CONFIRMED'
                                    WHERE id=? AND status='PENDING_PAYMENT'
                                    AND EXISTS (SELECT 1 FROM ledger WHERE order_id=? AND payment_id=?)""",
                                 (order_id, order_id, message["data"]["paymentId"]))
            if updated.rowcount:
                app.queue(db, "OrderConfirmed.v1", order_id, f"confirmed:{order_id}", status="CONFIRMED")
        elif lab["sink_failing"]:
            if row["attempts"] >= 9:
                db.execute("UPDATE outbox SET failed=TRUE WHERE id=?", (row["id"],))
                return True
            return False
        else:
            db.execute("INSERT INTO notifications VALUES (?,?,?) ON CONFLICT DO NOTHING",
                       (key, order_id, row["kind"]))
        db.execute("UPDATE outbox SET delivered=1 WHERE id=?", (row["id"],))
    return True


def run(app, stop):
    service = os.environ["SHOPNEST_SERVICE"]
    if service == "inventory":
        while not stop.wait(2):
            with app.transaction() as db:
                app.release_expired(db)
        return
    routes = {"payment": [], "order": [ROUTES["PaymentVerified.v1"]],
              "notifications": list(ROUTES.values())[1:]}[service]
    while not stop.is_set():
        try:
            config = pika.URLParameters(os.environ["SHOPNEST_AMQP"])
            config.blocked_connection_timeout = 5
            with pika.BlockingConnection(config) as connection:
                channel = connection.channel()
                channel.confirm_delivery()
                for route in ROUTES.values():
                    channel.queue_declare(queue=route, durable=True)
                while not stop.wait(.35):
                    connection.process_data_events()
                    if service != "notifications":
                        publish(app, channel, service)
                    for route in routes:
                        for _ in range(25):
                            method, _, body = channel.basic_get(queue=route)
                            if not method:
                                break
                            if consume(app, route, body):
                                channel.basic_ack(method.delivery_tag)
                            else:
                                channel.basic_nack(method.delivery_tag, requeue=True)
                                stop.wait(1)
                                break
        except (pika.exceptions.AMQPError, OSError):
            print("Waiting for RabbitMQ, retrying in two seconds")
        except Exception:
            traceback.print_exc()
        stop.wait(2)
