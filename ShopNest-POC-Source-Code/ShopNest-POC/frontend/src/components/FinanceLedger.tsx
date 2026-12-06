import { useEffect, useState } from 'react';
import { CheckCircle2, Lock, RefreshCw } from 'lucide-react';
import { type Actor, type LedgerEntry, type Settlement, formatPhp } from '../types';
import { apiFetch } from '../api';

interface Props {
  actor: Actor;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}

export function FinanceLedger({ actor, onToast }: Props) {
  const [entries, setEntries] = useState<LedgerEntry[]>([]);
  const [settlements, setSettlements] = useState<Settlement[]>([]);

  const load = async () => {
    const res = await apiFetch<{ entries: LedgerEntry[]; settlements: Settlement[] }>(
      '/v1/finance/ledger',
      actor
    );
    if (res.status === 200) {
      setEntries(res.data.entries);
      setSettlements(res.data.settlements);
    }
  };

  useEffect(() => {
    load();
  }, [actor.id]);

  const createSettlement = async (sellerId: string) => {
    const res = await apiFetch<{ error?: string }>('/v1/finance/settlements', actor, {
      method: 'POST',
      body: JSON.stringify({ sellerId }),
    });
    if (res.status >= 400) {
      onToast(res.data.error || 'Could not create settlement', 'err');
    } else {
      onToast(`Settlement batch created for ${sellerId}. Switch to another Finance user to approve (BR-03).`);
      load();
    }
  };

  const approveSettlement = async (id: string) => {
    const res = await apiFetch<{ error?: string }>(`/v1/finance/settlements/${id}/approve`, actor, {
      method: 'POST',
      body: JSON.stringify({}),
    });
    if (res.status >= 400) {
      onToast(res.data.error || 'Approval blocked', 'err');
    } else {
      onToast(`Settlement ${id} approved & disbursed!`);
      load();
    }
  };

  const unsettledSellers = Array.from(
    new Set(entries.filter((e) => !e.settlement_id).map((e) => e.seller_id))
  );

  return (
    <div className="space-y-12">
      <div className="flex flex-col justify-between gap-4 border-b border-[#E7E5E0] pb-6 sm:flex-row sm:items-end">
        <div>
          <p className="text-xs font-medium uppercase tracking-[0.16em] text-[#57534E]">Finance Ledger</p>
          <h1 className="mt-1 font-serif text-3xl text-[#141413]">Centavo Ledger & Dual-Approval Settlements</h1>
        </div>
        <div className="flex items-center gap-3">
          {unsettledSellers.map((sellerId) => (
            <button
              key={sellerId}
              onClick={() => createSettlement(sellerId)}
              className="bg-[#C84B31] px-3.5 py-2 text-xs font-medium text-white hover:bg-[#A93B24]"
            >
              Batch Payout: {sellerId}
            </button>
          ))}
          <button
            onClick={load}
            className="inline-flex items-center gap-2 border border-[#E7E5E0] bg-white px-3.5 py-2 text-xs font-medium text-[#141413] hover:bg-[#F3F1EC]"
          >
            <RefreshCw className="h-3.5 w-3.5" /> Refresh
          </button>
        </div>
      </div>

      {/* Settlements Dual-Approval */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="text-base font-semibold text-[#141413]">Seller Settlements</h2>
          <span className="text-xs text-[#57534E]">
            BR-03: Requester cannot self-approve. Switch between Elena (fin-1) & Rafael (fin-2).
          </span>
        </div>
        {settlements.length === 0 ? (
          <div className="border border-dashed border-[#E7E5E0] bg-white p-6 text-center text-sm text-[#57534E]">
            No settlement batches yet. Complete a Buyer order, then click "Batch Payout" above.
          </div>
        ) : (
          <div className="overflow-x-auto border border-[#E7E5E0] bg-white">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-[#E7E5E0] bg-[#F3F1EC] text-xs font-medium uppercase tracking-wider text-[#57534E]">
                <tr>
                  <th className="px-4 py-3">Settlement ID</th>
                  <th className="px-4 py-3">Seller</th>
                  <th className="px-4 py-3">Total Payable</th>
                  <th className="px-4 py-3">Requested By</th>
                  <th className="px-4 py-3">Approved By</th>
                  <th className="px-4 py-3">Status</th>
                  <th className="px-4 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#E7E5E0]">
                {settlements.map((stl) => {
                  const isSameUser = stl.requested_by === actor.id;
                  return (
                    <tr key={stl.id}>
                      <td className="px-4 py-3 font-mono text-xs">{stl.id}</td>
                      <td className="px-4 py-3 font-medium">{stl.seller_id}</td>
                      <td className="px-4 py-3 font-semibold text-[#15803D] tabular-nums">
                        {formatPhp(stl.total_centavos)}
                      </td>
                      <td className="px-4 py-3 font-mono text-xs text-[#57534E]">{stl.requested_by}</td>
                      <td className="px-4 py-3 font-mono text-xs text-[#57534E]">
                        {stl.approved_by || '—'}
                      </td>
                      <td className="px-4 py-3">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 text-xs font-medium ${
                            stl.status === 'DISBURSED'
                              ? 'bg-[#15803D]/10 text-[#15803D]'
                              : 'bg-[#B45309]/10 text-[#B45309]'
                          }`}
                        >
                          {stl.status === 'DISBURSED' && <CheckCircle2 className="h-3 w-3" />}
                          {stl.status}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">
                        {stl.status === 'PENDING_APPROVAL' && (
                          <button
                            onClick={() => approveSettlement(stl.id)}
                            className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium text-white ${
                              isSameUser
                                ? 'bg-[#8C877F] hover:bg-[#57534E]'
                                : 'bg-[#15803D] hover:bg-[#166534]'
                            }`}
                          >
                            {isSameUser && <Lock className="h-3 w-3" />}
                            Approve & Disburse
                          </button>
                        )}
                        {stl.provider_ref && (
                          <span className="font-mono text-xs text-[#57534E]">{stl.provider_ref}</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* Auditable Centavo Ledger */}
      <section className="space-y-4">
        <div className="flex items-baseline justify-between">
          <h2 className="text-base font-semibold text-[#141413]">Immutable Centavo Ledger (BR-04)</h2>
          <span className="text-xs text-[#57534E]">10% platform commission · zero provider fees</span>
        </div>
        <div className="overflow-x-auto border border-[#E7E5E0] bg-white">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-[#E7E5E0] bg-[#F3F1EC] text-xs font-medium uppercase tracking-wider text-[#57534E]">
              <tr>
                <th className="px-4 py-3">Order ID</th>
                <th className="px-4 py-3">Payment ID</th>
                <th className="px-4 py-3">Seller</th>
                <th className="px-4 py-3 text-right">Gross</th>
                <th className="px-4 py-3 text-right">Commission (10%)</th>
                <th className="px-4 py-3 text-right">Seller Payable</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E7E5E0]">
              {entries.length === 0 ? (
                <tr>
                  <td colSpan={6} className="px-4 py-8 text-center text-sm text-[#57534E]">
                    No verified payment ledger entries yet.
                  </td>
                </tr>
              ) : (
                entries.map((e) => (
                  <tr key={e.order_id}>
                    <td className="px-4 py-3 font-mono text-xs">{e.order_id.slice(0, 8)}</td>
                    <td className="px-4 py-3 font-mono text-xs text-[#57534E]">{e.payment_id}</td>
                    <td className="px-4 py-3 text-[#57534E]">{e.seller_id}</td>
                    <td className="px-4 py-3 text-right tabular-nums">{formatPhp(e.gross)}</td>
                    <td className="px-4 py-3 text-right text-[#57534E] tabular-nums">
                      {formatPhp(e.commission)}
                    </td>
                    <td className="px-4 py-3 text-right font-semibold text-[#15803D] tabular-nums">
                      {formatPhp(e.seller_payable)}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </section>
    </div>
  );
}
