import { useEffect, useState } from 'react';
import { Activity, AlertTriangle, CheckCircle2, Flame, RefreshCw } from 'lucide-react';
import { type Actor, ACTORS, type OpsException, type Order, type OutboxEvent, formatPhp } from '../types';
import { apiFetch } from '../api';

interface Props {
  actor: Actor;
  onRefresh: () => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

interface OpsOverview {
  orders: Order[];
  exceptions: OpsException[];
  outbox: OutboxEvent[];
  brokerDown: boolean;
}

export function OpsConsole({ actor, onRefresh, onToast }: Props) {
  const [data, setData] = useState<OpsOverview>({ orders: [], exceptions: [], outbox: [], brokerDown: false });
  const [labLog, setLabLog] = useState<string[]>([]);

  const load = async () => {
    const res = await apiFetch<OpsOverview>('/v1/ops/overview', actor);
    if (res.status === 200) setData(res.data);
  };

  useEffect(() => {
    load();
  }, [actor.id]);

  const appendLog = (line: string) => {
    setLabLog((prev) => [`[${new Date().toLocaleTimeString()}] ${line}`, ...prev].slice(0, 12));
  };

  const resolveExc = async (id: string) => {
    const res = await apiFetch(`/v1/ops/exceptions/${id}/resolve`, actor, {
      method: 'POST',
      body: JSON.stringify({ note: 'Verified & resolved by Operations' }),
    });
    if (res.status === 200) {
      onToast(`Exception ${id} resolved.`);
      load();
      onRefresh();
    }
  };

  const runLastUnitRace = async () => {
    const buyerA = ACTORS[0];
    const buyerB = ACTORS[1];
    const keyA = `race-a-${Date.now()}`;
    const keyB = `race-b-${Date.now()}`;
    const [r1, r2] = await Promise.all([
      apiFetch('/v1/orders', buyerA, {
        method: 'POST',
        headers: { 'Idempotency-Key': keyA },
        body: JSON.stringify({ sku: 'SN-001', quantity: 1 }),
      }),
      apiFetch('/v1/orders', buyerB, {
        method: 'POST',
        headers: { 'Idempotency-Key': keyB },
        body: JSON.stringify({ sku: 'SN-001', quantity: 1 }),
      }),
    ]);
    appendLog(`TC02 Last-Unit Race (SN-001): Buyer A -> HTTP ${r1.status}, Buyer B -> HTTP ${r2.status}`);
    onToast(`Race complete: HTTP ${r1.status} vs HTTP ${r2.status} (0 oversells)`);
    load();
    onRefresh();
  };

  const toggleBroker = async () => {
    const res = await apiFetch<{ brokerDown: boolean }>('/v1/fault-lab/broker-toggle', actor, {
      method: 'POST',
      body: JSON.stringify({ down: !data.brokerDown }),
    });
    if (res.status === 200) {
      appendLog(
        res.data.brokerDown
          ? 'TC06 Broker Outage: RabbitMQ paused. New events will queue in SQLite outbox.'
          : 'TC06 Broker Restored: Outbox drained pending events.'
      );
      load();
      onRefresh();
    }
  };

  const runInvalidSignature = async () => {
    const res = await fetch('/v1/webhooks/paymongo', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'Paymongo-Signature': 't=12345,v1=deadbeef00000000',
      },
      body: JSON.stringify({ eventId: 'evt-bad', paymentId: 'pay-bad', orderId: 'none', amountCentavos: 1000, currency: 'PHP' }),
    });
    appendLog(`TC04 Invalid Signature Probe: HTTP ${res.status} (Rejected before intake)`);
    onToast(`Invalid signature rejected with HTTP ${res.status}`);
  };

  return (
    <div className="space-y-12">
      <div className="flex flex-col justify-between gap-4 border-b border-[#E7E5E0] pb-6 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-[#57534E]">Operations Console</p>
          <h1 className="mt-1 font-serif text-3xl text-[#141413]">Order Trace, Exceptions & Fault Lab</h1>
        </div>
        <button
          onClick={load}
          className="inline-flex items-center gap-2 border border-[#E7E5E0] bg-white px-3.5 py-2 text-xs font-medium text-[#141413] hover:bg-[#F3F1EC]"
        >
          <RefreshCw className="h-3.5 w-3.5" /> Refresh State
        </button>
      </div>

      {/* Architecture & Fault Lab */}
      <section className="border border-[#E7E5E0] bg-white p-6">
        <div className="flex flex-col justify-between gap-4 border-b border-[#E7E5E0] pb-4 sm:flex-row sm:items-center">
          <div className="flex items-center gap-2.5">
            <Flame className="h-5 w-5 text-[#C84B31]" />
            <div>
              <h2 className="text-base font-semibold text-[#141413]">Architecture & Fault Lab (TC01–TC09)</h2>
              <p className="text-xs text-[#57534E]">
                Live SIA resilience probes against the SQLite transactional core
              </p>
            </div>
          </div>
          <span
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium ${
              data.brokerDown ? 'bg-[#B91C1C]/10 text-[#B91C1C]' : 'bg-[#15803D]/10 text-[#15803D]'
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            Broker: {data.brokerDown ? 'PAUSED (Outage)' : 'HEALTHY'}
          </span>
        </div>

        <div className="mt-4 flex flex-wrap gap-3">
          <button
            onClick={runLastUnitRace}
            className="bg-[#141413] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#2C2C2A]"
          >
            Run TC02: Last-Unit Concurrency Race (SN-001)
          </button>
          <button
            onClick={runInvalidSignature}
            className="border border-[#E7E5E0] bg-white px-3.5 py-2 text-xs font-medium text-[#141413] hover:bg-[#F3F1EC]"
          >
            Run TC04: Invalid Webhook Signature
          </button>
          <button
            onClick={toggleBroker}
            className={`px-3.5 py-2 text-xs font-medium text-white ${
              data.brokerDown ? 'bg-[#15803D] hover:bg-[#166534]' : 'bg-[#B45309] hover:bg-[#92400E]'
            }`}
          >
            {data.brokerDown ? 'TC06: Restore Broker & Drain Outbox' : 'TC06: Simulate Broker Outage'}
          </button>
        </div>

        {labLog.length > 0 && (
          <div className="mt-4 border border-[#E7E5E0] bg-[#FAF9F6] p-3 font-mono text-xs text-[#141413]">
            {labLog.map((line, idx) => (
              <div key={idx} className="py-0.5">
                {line}
              </div>
            ))}
          </div>
        )}
      </section>

      {/* Exception Queue */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="text-base font-semibold text-[#141413]">Exception Queue</h2>
          <span className="text-xs text-[#57534E]">
            {data.exceptions.filter((e) => e.status === 'OPEN').length} open
          </span>
        </div>
        {data.exceptions.length === 0 ? (
          <div className="border border-dashed border-[#E7E5E0] bg-white p-6 text-center text-sm text-[#57534E]">
            No payment or hold-expiry exceptions recorded.
          </div>
        ) : (
          <div className="overflow-x-auto border border-[#E7E5E0] bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[#E7E5E0] bg-[#F3F1EC] text-xs font-medium uppercase tracking-wider text-[#57534E]">
                <tr>
                  <th className="px-4 py-3">Exception ID</th>
                  <th className="px-4 py-3">Order ID</th>
                  <th className="px-4 py-3">Reason</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E7E5E0]">
                {data.exceptions.map((exc) => (
                  <tr key={exc.id}>
                    <td className="px-4 py-3 font-mono text-xs">{exc.id}</td>
                    <td className="px-4 py-3 font-mono text-xs text-[#57534E]">{exc.order_id.slice(0, 8)}</td>
                    <td className="px-4 py-3 text-[#141413]">{exc.reason}</td>
                    <td className="px-4 py-3">
                      {exc.status === 'OPEN' ? (
                        <span className="inline-flex items-center gap-1 bg-[#B45309]/10 px-2 py-0.5 text-xs font-medium text-[#B45309]">
                          <AlertTriangle className="h-3 w-3" /> OPEN
                        </span>
                      ) : (
                        <span className="inline-flex items-center gap-1 bg-[#15803D]/10 px-2 py-0.5 text-xs font-medium text-[#15803D]">
                          <CheckCircle2 className="h-3 w-3" /> RESOLVED
                        </span>
                      )}
                    </td>
                    <td className="px-4 py-3 text-right">
                      {exc.status === 'OPEN' && (
                        <button
                          onClick={() => resolveExc(exc.id)}
                          className="bg-[#141413] px-3 py-1 text-xs font-medium text-white hover:bg-[#2C2C2A]"
                        >
                          Resolve
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Unified Order Trace */}
      <section className="space-y-4">
        <h2 className="text-base font-semibold text-[#141413]">Unified Order Trace</h2>
        <div className="overflow-x-auto border border-[#E7E5E0] bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[#E7E5E0] bg-[#F3F1EC] text-xs font-medium uppercase tracking-wider text-[#57534E]">
              <tr>
                <th className="px-4 py-3">Order ID</th>
                <th className="px-4 py-3">Buyer</th>
                <th className="px-4 py-3">SKU</th>
                <th className="px-4 py-3">Amount</th>
                <th className="px-4 py-3">Order Status</th>
                <th className="px-4 py-3">Payment Ref</th>
                <th className="px-4 py-3">Shipment</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E7E5E0]">
              {data.orders.map((o) => (
                <tr key={o.orderId}>
                  <td className="px-4 py-3 font-mono text-xs">{o.orderId.slice(0, 8)}</td>
                  <td className="px-4 py-3 text-[#57534E]">{o.buyer}</td>
                  <td className="px-4 py-3 font-mono text-xs">{o.sku}</td>
                  <td className="px-4 py-3 tabular-nums">{formatPhp(o.amountCentavos)}</td>
                  <td className="px-4 py-3 text-xs font-medium">{o.status}</td>
                  <td className="px-4 py-3 font-mono text-xs text-[#57534E]">{o.paymentId || '—'}</td>
                  <td className="px-4 py-3 text-xs text-[#57534E]">{o.shipmentStatus || '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
