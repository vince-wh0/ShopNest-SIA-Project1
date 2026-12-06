import { useEffect, useState } from 'react';
import { Clock, CheckCircle2, AlertTriangle, PackageCheck, ShieldCheck, ArrowRight, X } from 'lucide-react';
import { type Actor, type CatalogItem, type Order, formatPhp } from '../types';
import { apiFetch } from '../api';

interface Props {
  actor: Actor;
  catalog: CatalogItem[];
  orders: Order[];
  onRefresh: () => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

export function BuyerStorefront({ actor, catalog, orders, onRefresh, onToast }: Props) {
  const [activeOrder, setActiveOrder] = useState<Order | null>(null);
  const [busySku, setBusySku] = useState<string | null>(null);
  const [now, setNow] = useState(() => Date.now() / 1000);

  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000);
    return () => clearInterval(timer);
  }, []);

  const handleCheckout = async (item: CatalogItem) => {
    setBusySku(item.sku);
    try {
      const key = `ui-${actor.id}-${item.sku}-${Date.now()}`;
      const { status, data } = await apiFetch<Order & { error?: string }>('/v1/orders', actor, {
        method: 'POST',
        headers: { 'Idempotency-Key': key },
        body: JSON.stringify({ sku: item.sku, quantity: 1 }),
      });
      if (status >= 400) {
        onToast(data.error || 'Checkout failed', 'err');
      } else {
        setActiveOrder({ ...data, productTitle: item.title });
        onToast(`Stock reserved for ${item.title}. Complete payment before hold expires.`);
        onRefresh();
      }
    } finally {
      setBusySku(null);
    }
  };

  const simulatePayment = async (orderId: string, mode: 'EXACT' | 'WRONG_AMOUNT' | 'EXPIRE_FIRST') => {
    const { status, data } = await apiFetch<{ result?: string; error?: string }>(
      '/v1/payments/simulate-checkout',
      actor,
      {
        method: 'POST',
        body: JSON.stringify({ orderId, mode }),
      }
    );
    if (status >= 400) {
      onToast(data.error || 'Payment simulation failed', 'err');
    } else if (data.result === 'VERIFIED') {
      onToast('Payment verified via PayMongo webhook. Order released to seller!');
      setActiveOrder(null);
    } else {
      onToast('Payment flagged for PAYMENT_REVIEW in Operations Console.', 'err');
      setActiveOrder(null);
    }
    onRefresh();
  };

  return (
    <div className="space-y-16">
      {/* Editorial Hero */}
      <section className="border-b border-[#E7E5E0] pb-12 pt-4">
        <div className="max-w-3xl space-y-4">
          <p className="text-xs font-medium uppercase tracking-[0.18em] text-[#C84B31]">
            Direct from Local Makers
          </p>
          <h1 className="font-serif text-4xl leading-[1.08] tracking-tight text-[#141413] sm:text-5xl">
            Small-batch Philippine goods, with verified stock and traceable checkout.
          </h1>
          <p className="max-w-2xl text-base leading-relaxed text-[#57534E]">
            Every item is reserved atomically at checkout, paid through hosted verification, and tracked from the maker’s studio to your door.
          </p>
        </div>
      </section>

      {/* Catalog Grid */}
      <section className="space-y-6">
        <div className="flex items-baseline justify-between border-b border-[#E7E5E0] pb-3">
          <h2 className="font-serif text-2xl text-[#141413]">Curated Marketplace</h2>
          <span className="text-xs text-[#57534E] tabular-nums">{catalog.length} active listings</span>
        </div>

        <div className="grid grid-cols-1 gap-8 sm:grid-cols-2 lg:grid-cols-3">
          {catalog.map((item) => {
            const soldOut = item.available <= 0;
            const lastUnit = item.available === 1;
            return (
              <article
                key={item.sku}
                className="group flex flex-col justify-between border border-[#E7E5E0] bg-white transition-transform duration-200 hover:-translate-y-0.5"
              >
                <div>
                  <div className="aspect-[4/3] w-full overflow-hidden bg-[#F3F1EC]">
                    <img
                      src={item.imageUrl}
                      alt={item.title}
                      className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-[1.02]"
                    />
                  </div>
                  <div className="space-y-2 p-5">
                    <div className="flex items-center justify-between text-xs text-[#57534E]">
                      <span className="uppercase tracking-wider">{item.category}</span>
                      <span className="font-mono">{item.sku}</span>
                    </div>
                    <h3 className="text-lg font-semibold text-[#141413]">{item.title}</h3>
                    <p className="text-sm leading-relaxed text-[#57534E]">{item.description}</p>
                  </div>
                </div>

                <div className="flex items-center justify-between border-t border-[#E7E5E0] px-5 py-4">
                  <div>
                    <div className="text-lg font-semibold text-[#141413] tabular-nums">
                      {formatPhp(item.unitCentavos)}
                    </div>
                    <div
                      className={`text-xs font-medium ${
                        soldOut ? 'text-[#B91C1C]' : lastUnit ? 'text-[#B45309]' : 'text-[#57534E]'
                      }`}
                    >
                      {soldOut ? 'Out of stock' : lastUnit ? '1 unit left' : `${item.available} in stock`}
                    </div>
                  </div>
                  <button
                    disabled={soldOut || busySku === item.sku}
                    onClick={() => handleCheckout(item)}
                    className="inline-flex items-center gap-2 bg-[#C84B31] px-4 py-2.5 text-sm font-medium text-white transition-colors hover:bg-[#A93B24] active:scale-[0.98] disabled:cursor-not-allowed disabled:bg-[#E7E5E0] disabled:text-[#8C877F]"
                  >
                    {busySku === item.sku ? 'Reserving…' : soldOut ? 'Sold Out' : 'Buy Now'}
                    {!soldOut && <ArrowRight className="h-4 w-4" />}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      </section>

      {/* Buyer Order Timeline */}
      <section className="space-y-6">
        <div className="flex items-baseline justify-between border-b border-[#E7E5E0] pb-3">
          <h2 className="font-serif text-2xl text-[#141413]">Your Order Timeline</h2>
          <span className="text-xs text-[#57534E]">Signed in as {actor.name}</span>
        </div>

        {orders.length === 0 ? (
          <div className="border border-dashed border-[#E7E5E0] bg-white p-10 text-center text-sm text-[#57534E]">
            No orders yet. Select any item above to test atomic stock reservation and hosted checkout.
          </div>
        ) : (
          <div className="space-y-4">
            {orders.map((ord) => {
              const remaining = Math.max(0, Math.floor(ord.expiresAt - now));
              return (
                <div
                  key={ord.orderId}
                  className="flex flex-col justify-between gap-4 border border-[#E7E5E0] bg-white p-5 sm:flex-row sm:items-center"
                >
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <span className="font-mono text-xs text-[#57534E]">{ord.orderId.slice(0, 8)}</span>
                      <StatusBadge status={ord.status} shipmentStatus={ord.shipmentStatus} />
                      {ord.status === 'PENDING_PAYMENT' && (
                        <span className="inline-flex items-center gap-1 text-xs font-medium text-[#B45309] tabular-nums">
                          <Clock className="h-3.5 w-3.5" /> Hold expires in {remaining}s
                        </span>
                      )}
                    </div>
                    <div className="text-base font-semibold text-[#141413]">
                      {ord.productTitle || ord.sku} × {ord.quantity}
                    </div>
                    <div className="text-sm text-[#57534E] tabular-nums">
                      Total: <span className="font-medium text-[#141413]">{formatPhp(ord.amountCentavos)}</span>
                      {ord.paymentId && (
                        <span className="ml-3 font-mono text-xs">Ref: {ord.paymentId}</span>
                      )}
                    </div>
                  </div>

                  {ord.status === 'PENDING_PAYMENT' && (
                    <button
                      onClick={() => setActiveOrder(ord)}
                      className="bg-[#141413] px-4 py-2 text-sm font-medium text-white transition-colors hover:bg-[#2C2C2A]"
                    >
                      Open PayMongo Checkout
                    </button>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Interactive PayMongo Hosted Checkout Modal */}
      {activeOrder && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/45 p-4">
          <div className="w-full max-w-md border border-[#E7E5E0] bg-white p-6 shadow-xl">
            <div className="flex items-start justify-between border-b border-[#E7E5E0] pb-4">
              <div>
                <p className="text-xs font-medium uppercase tracking-wider text-[#15803D]">
                  PayMongo Hosted Checkout (Simulator)
                </p>
                <h3 className="mt-1 text-lg font-semibold text-[#141413]">
                  {activeOrder.productTitle || activeOrder.sku}
                </h3>
              </div>
              <button
                onClick={() => setActiveOrder(null)}
                className="text-[#57534E] hover:text-[#141413]"
                aria-label="Close modal"
              >
                <X className="h-5 w-5" />
              </button>
            </div>

            <div className="my-5 space-y-2 bg-[#FAF9F6] p-4 text-sm">
              <div className="flex justify-between">
                <span className="text-[#57534E]">Order ID</span>
                <span className="font-mono text-xs text-[#141413]">{activeOrder.orderId.slice(0, 13)}…</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[#57534E]">Amount Due</span>
                <span className="font-semibold text-[#141413] tabular-nums">
                  {formatPhp(activeOrder.amountCentavos)}
                </span>
              </div>
            </div>

            <div className="space-y-2.5">
              <button
                onClick={() => simulatePayment(activeOrder.orderId, 'EXACT')}
                className="flex w-full items-center justify-center gap-2 bg-[#15803D] px-4 py-2.5 text-sm font-medium text-white hover:bg-[#166534]"
              >
                <ShieldCheck className="h-4 w-4" />
                Pay {formatPhp(activeOrder.amountCentavos)} via GCash (Valid Webhook)
              </button>
              <button
                onClick={() => simulatePayment(activeOrder.orderId, 'WRONG_AMOUNT')}
                className="flex w-full items-center justify-center gap-2 border border-[#E7E5E0] bg-white px-4 py-2 text-xs font-medium text-[#B45309] hover:bg-[#FAF9F6]"
              >
                <AlertTriangle className="h-3.5 w-3.5" />
                Simulate Wrong Amount (Triggers PAYMENT_REVIEW)
              </button>
              <button
                onClick={() => simulatePayment(activeOrder.orderId, 'EXPIRE_FIRST')}
                className="flex w-full items-center justify-center gap-2 border border-[#E7E5E0] bg-white px-4 py-2 text-xs font-medium text-[#B91C1C] hover:bg-[#FAF9F6]"
              >
                <Clock className="h-3.5 w-3.5" />
                Simulate Expired Hold + Late Payment (TC05)
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function StatusBadge({ status, shipmentStatus }: { status: string; shipmentStatus: string | null }) {
  if (shipmentStatus === 'DELIVERED') {
    return (
      <span className="inline-flex items-center gap-1 bg-[#15803D]/10 px-2.5 py-0.5 text-xs font-medium text-[#15803D]">
        <PackageCheck className="h-3.5 w-3.5" /> Delivered
      </span>
    );
  }
  if (shipmentStatus === 'SHIPPED') {
    return (
      <span className="inline-flex items-center gap-1 bg-[#15803D]/10 px-2.5 py-0.5 text-xs font-medium text-[#15803D]">
        In Transit
      </span>
    );
  }
  if (status === 'CONFIRMED') {
    return (
      <span className="inline-flex items-center gap-1 bg-[#15803D]/10 px-2.5 py-0.5 text-xs font-medium text-[#15803D]">
        <CheckCircle2 className="h-3.5 w-3.5" /> Paid & Confirmed
      </span>
    );
  }
  if (status === 'EXPIRED') {
    return (
      <span className="inline-flex items-center gap-1 bg-[#B91C1C]/10 px-2.5 py-0.5 text-xs font-medium text-[#B91C1C]">
        Hold Expired
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 bg-[#B45309]/10 px-2.5 py-0.5 text-xs font-medium text-[#B45309]">
      Pending Payment
    </span>
  );
}
