import { useState } from 'react';
import { Truck, PackageCheck, Save } from 'lucide-react';
import { type Actor, type CatalogItem, type Order, formatPhp } from '../types';
import { apiFetch } from '../api';

interface Props {
  actor: Actor;
  catalog: CatalogItem[];
  orders: Order[];
  onRefresh: () => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

export function SellerHub({ actor, catalog, orders, onRefresh, onToast }: Props) {
  const myItems = catalog.filter((item) => item.sellerId === actor.id);
  const [edits, setEdits] = useState<Record<string, { pricePhp: string; available: string }>>({});

  const getEdit = (item: CatalogItem) =>
    edits[item.sku] ?? {
      pricePhp: (item.unitCentavos / 100).toFixed(2),
      available: String(item.available),
    };

  const saveStock = async (item: CatalogItem) => {
    const draft = getEdit(item);
    const unitCentavos = Math.round(parseFloat(draft.pricePhp) * 100);
    const available = parseInt(draft.available, 10);
    const { status, data } = await apiFetch<{ error?: string }>(
      `/v1/seller/listings/${item.sku}`,
      actor,
      {
        method: 'PATCH',
        body: JSON.stringify({ unitCentavos, available }),
      }
    );
    if (status >= 400) {
      onToast(data.error || 'Failed to update listing', 'err');
    } else {
      onToast(`Updated ${item.sku} stock & price centrally.`);
      onRefresh();
    }
  };

  const advanceShipment = async (orderId: string, nextStatus: 'SHIPPED' | 'DELIVERED') => {
    const seq = nextStatus === 'SHIPPED' ? 1 : 2;
    const { status, data } = await apiFetch<{ error?: string }>(
      `/v1/orders/${orderId}/dispatch`,
      actor,
      {
        method: 'POST',
        body: JSON.stringify({ status: nextStatus, sequence: seq }),
      }
    );
    if (status >= 400) {
      onToast(data.error || 'Failed to update shipment', 'err');
    } else {
      onToast(`Order ${orderId.slice(0, 8)} marked ${nextStatus}.`);
      onRefresh();
    }
  };

  const confirmedOrders = orders.filter((o) => o.status === 'CONFIRMED');
  const totalNet = confirmedOrders.reduce((acc, o) => acc + (o.sellerPayableCentavos || 0), 0);

  return (
    <div className="space-y-12">
      <div className="flex flex-col justify-between gap-4 border-b border-[#E7E5E0] pb-6 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-[#57534E]">Seller Hub</p>
          <h1 className="mt-1 font-serif text-3xl text-[#141413]">{actor.name}</h1>
        </div>
        <div className="border border-[#E7E5E0] bg-white px-5 py-3 text-right">
          <div className="text-xs text-[#57534E]">Net Seller Payable (Confirmed)</div>
          <div className="text-xl font-semibold text-[#15803D] tabular-nums">{formatPhp(totalNet)}</div>
        </div>
      </div>

      {/* Centralized Inventory Table */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="text-base font-semibold text-[#141413]">Centralized Stock & Pricing</h2>
          <span className="text-xs text-[#57534E]">Replaces disconnected Seller Excel sheets</span>
        </div>
        <div className="overflow-x-auto border border-[#E7E5E0] bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[#E7E5E0] bg-[#F3F1EC] text-xs font-medium uppercase tracking-wider text-[#57534E]">
              <tr>
                <th className="px-4 py-3">SKU</th>
                <th className="px-4 py-3">Product</th>
                <th className="px-4 py-3">Unit Price (₱)</th>
                <th className="px-4 py-3">Available Stock</th>
                <th className="px-4 py-3 text-right">Action</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E7E5E0]">
              {myItems.map((item) => {
                const draft = getEdit(item);
                return (
                  <tr key={item.sku}>
                    <td className="px-4 py-3 font-mono text-xs text-[#57534E]">{item.sku}</td>
                    <td className="px-4 py-3 font-medium text-[#141413]">{item.title}</td>
                    <td className="px-4 py-3">
                      <input
                        type="number"
                        step="0.01"
                        value={draft.pricePhp}
                        onChange={(e) =>
                          setEdits((prev) => ({
                            ...prev,
                            [item.sku]: { ...draft, pricePhp: e.target.value },
                          }))
                        }
                        className="w-28 border border-[#E7E5E0] px-2.5 py-1 text-sm tabular-nums focus:border-[#141413] focus:outline-none"
                      />
                    </td>
                    <td className="px-4 py-3">
                      <input
                        type="number"
                        min="0"
                        value={draft.available}
                        onChange={(e) =>
                          setEdits((prev) => ({
                            ...prev,
                            [item.sku]: { ...draft, available: e.target.value },
                          }))
                        }
                        className="w-20 border border-[#E7E5E0] px-2.5 py-1 text-sm tabular-nums focus:border-[#141413] focus:outline-none"
                      />
                    </td>
                    <td className="px-4 py-3 text-right">
                      <button
                        onClick={() => saveStock(item)}
                        className="inline-flex items-center gap-1.5 bg-[#141413] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#2C2C2A]"
                      >
                        <Save className="h-3.5 w-3.5" /> Save
                      </button>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      {/* Fulfillment Queue */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="text-base font-semibold text-[#141413]">Verified Fulfillment Queue</h2>
          <span className="text-xs text-[#57534E]">BR-02: Only orders with verified payment appear here</span>
        </div>
        {confirmedOrders.length === 0 ? (
          <div className="border border-dashed border-[#E7E5E0] bg-white p-8 text-center text-sm text-[#57534E]">
            No verified orders awaiting fulfillment for {actor.name}.
          </div>
        ) : (
          <div className="overflow-x-auto border border-[#E7E5E0] bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[#E7E5E0] bg-[#F3F1EC] text-xs font-medium uppercase tracking-wider text-[#57534E]">
                <tr>
                  <th className="px-4 py-3">Order ID</th>
                  <th className="px-4 py-3">Item</th>
                  <th className="px-4 py-3">Buyer</th>
                  <th className="px-4 py-3">Net Payable</th>
                  <th className="px-4 py-3">Shipment</th>
                  <th className="px-4 py-3 text-right">Carrier Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E7E5E0]">
                {confirmedOrders.map((ord) => (
                  <tr key={ord.orderId}>
                    <td className="px-4 py-3 font-mono text-xs text-[#57534E]">{ord.orderId.slice(0, 8)}</td>
                    <td className="px-4 py-3 font-medium text-[#141413]">
                      {ord.productTitle} × {ord.quantity}
                    </td>
                    <td className="px-4 py-3 text-[#57534E]">{ord.buyer}</td>
                    <td className="px-4 py-3 font-medium text-[#15803D] tabular-nums">
                      {formatPhp(ord.sellerPayableCentavos || 0)}
                    </td>
                    <td className="px-4 py-3">
                      <span className="inline-block bg-[#F3F1EC] px-2 py-0.5 text-xs font-medium text-[#141413]">
                        {ord.shipmentStatus || 'READY_TO_SHIP'}
                      </span>
                    </td>
                    <td className="px-4 py-3 text-right">
                      {!ord.shipmentStatus && (
                        <button
                          onClick={() => advanceShipment(ord.orderId, 'SHIPPED')}
                          className="inline-flex items-center gap-1.5 bg-[#C84B31] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#A93B24]"
                        >
                          <Truck className="h-3.5 w-3.5" /> Dispatch
                        </button>
                      )}
                      {ord.shipmentStatus === 'SHIPPED' && (
                        <button
                          onClick={() => advanceShipment(ord.orderId, 'DELIVERED')}
                          className="inline-flex items-center gap-1.5 bg-[#15803D] px-3 py-1.5 text-xs font-medium text-white hover:bg-[#166534]"
                        >
                          <PackageCheck className="h-3.5 w-3.5" /> Mark Delivered
                        </button>
                      )}
                      {ord.shipmentStatus === 'DELIVERED' && (
                        <span className="text-xs font-medium text-[#15803D]">Completed</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
}
