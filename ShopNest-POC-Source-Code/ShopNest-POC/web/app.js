"use strict";

const byId = (id) => document.getElementById(id);
const money = new Intl.NumberFormat("en-PH", { style: "currency", currency: "PHP" });
const buyers = ["alex", "sam"];
let catalog;
let order;
let checkoutKey;
let busy = false;
let buyer = sessionStorage.getItem("shopnest.buyer") || "alex";
if (!buyers.includes(buyer)) buyer = "alex";
byId("buyer").value = buyer;

const orderKey = () => "shopnest.order." + buyer;

async function api(path, { payload, key } = {}) {
  const headers = { Authorization: "Bearer fixture-buyer-" + buyer };
  if (key) headers["Idempotency-Key"] = key;
  if (payload) headers["Content-Type"] = "application/json";
  const response = await fetch(path, {
    method: payload ? "POST" : "GET",
    headers,
    ...(payload ? { body: JSON.stringify(payload) } : {}),
  });
  const data = await response.json();
  if (!response.ok) {
    const error = new Error(data.error || "Request failed.");
    error.status = response.status;
    throw error;
  }
  return data;
}

function message(text, error = false) {
  const panel = byId("action-message");
  panel.textContent = text;
  panel.hidden = !text;
  panel.classList.toggle("error", error);
}

function render() {
  if (catalog) {
    byId("product-name").textContent = catalog.name;
    byId("sku").textContent = catalog.sku + " · Qty 1";
    byId("unit-price").textContent = money.format(catalog.unitCentavos / 100);
    byId("availability").textContent = catalog.available ? catalog.available + " in stock" : "Out of stock";
  }
  byId("total").textContent = order || catalog ? money.format((order?.amountCentavos ?? catalog.unitCentavos) / 100) : "—";
  const pending = order?.status === "PENDING_PAYMENT";
  const confirmed = order?.status === "CONFIRMED";
  const expired = order?.status === "EXPIRED";
  byId("reserve").hidden = pending || confirmed;
  byId("reserve").disabled = busy || !catalog?.available;
  byId("payment").hidden = !pending;
  byId("empty-tracking").hidden = Boolean(order);
  byId("order-tracking").hidden = !order;
  for (const id of ["buyer", "payment", "dispatch", "deliver", "refresh"]) byId(id).disabled = busy;
  if (!order) return;

  const shipped = ["SHIPPED", "DELIVERED"].includes(order.shipmentStatus);
  const delivered = order.shipmentStatus === "DELIVERED";
  byId("order-status").textContent = delivered ? "Delivered" : shipped ? "Shipped" :
    confirmed ? "Payment confirmed" : expired ? "Reservation expired" : "Awaiting payment";
  byId("order-reference").textContent = order.orderId;
  const progress = { stock: pending || confirmed, payment: confirmed, shipment: shipped, delivery: delivered };
  for (const [step, done] of Object.entries(progress)) {
    const item = byId("step-" + step);
    item.classList.toggle("done", done);
    item.querySelector("small").hidden = !done;
  }
  byId("dispatch").hidden = !confirmed || shipped;
  byId("deliver").hidden = !shipped || delivered;
}

async function load() {
  const reference = sessionStorage.getItem(orderKey());
  catalog = await api("/v1/demo/catalog");
  if (!reference) return;
  try {
    order = await api("/v1/orders/" + encodeURIComponent(reference));
  } catch (error) {
    if (error.status !== 404) throw error;
    sessionStorage.removeItem(orderKey());
    order = undefined;
  }
}

async function perform(action) {
  if (busy) return;
  busy = true;
  message("");
  render();
  try {
    await action();
  } catch (error) {
    message(error.message, true);
  } finally {
    busy = false;
    render();
  }
}

byId("buyer").addEventListener("change", (event) => perform(async () => {
  buyer = event.target.value;
  sessionStorage.setItem("shopnest.buyer", buyer);
  order = undefined;
  checkoutKey = undefined;
  await load();
}));

byId("checkout-form").addEventListener("submit", (event) => {
  event.preventDefault();
  return perform(async () => {
    checkoutKey ||= crypto.randomUUID();
    try {
      order = await api("/v1/orders", { key: checkoutKey, payload: { sku: catalog.sku, quantity: 1 } });
    } catch (error) {
      if (error.status === 409) catalog = await api("/v1/demo/catalog");
      throw error;
    }
    checkoutKey = undefined;
    sessionStorage.setItem(orderKey(), order.orderId);
    catalog = await api("/v1/demo/catalog");
    message("Item reserved. You can now simulate payment.");
  });
});

function demoAction(action, successMessage) {
  return perform(async () => {
    const result = await api("/v1/demo/actions", { payload: { orderId: order.orderId, action } });
    order = result.order;
    catalog = await api("/v1/demo/catalog");
    const review = result.result === "PAYMENT_REVIEW";
    message(review ? "Payment was held for review. The order remains unconfirmed." : successMessage, review);
  });
}

byId("payment").addEventListener("click", () => demoAction("payment", "Payment confirmed."));
byId("dispatch").addEventListener("click", () => demoAction("SHIPPED", "Shipment dispatched."));
byId("deliver").addEventListener("click", () => demoAction("DELIVERED", "Order delivered."));
byId("refresh").addEventListener("click", () => perform(load));
perform(load);
