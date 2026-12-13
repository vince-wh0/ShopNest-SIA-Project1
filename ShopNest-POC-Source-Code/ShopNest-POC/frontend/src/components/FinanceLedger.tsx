import { request, usePortal } from '../api'
import { formatPhp, type Actor, type Settlement, type LedgerEntry } from '../types'
import { Feedback, Refresh } from './Shared'

interface Adjustment {
  id: string
  order_id: string
  delta_centavos: number
  reference: string
  reason: string
  requested_by: string
  approved_by: string | null
  created_at: number
}

function readFinance(actor: Actor) {
  return request<{ entries: LedgerEntry[]; settlements: Settlement[]; adjustments?: Adjustment[] }>(
    actor,
    'finance/ledger',
  )
}
export function FinanceLedger({ actor }: { actor: Actor }) {
  const portal = usePortal(actor, readFinance)
  const { data, pending, run } = portal
  const entries = data?.entries ?? []
  const batches = data?.settlements ?? []
  const adjustments = data?.adjustments
  const balances = new Map<string, number>()
  entries
    .filter((e) => !e.settlement_id)
    .forEach((e) => balances.set(e.seller_id, (balances.get(e.seller_id) ?? 0) + e.seller_payable))
  const total = (key: 'gross' | 'commission' | 'seller_payable') =>
    entries.reduce((sum, e) => sum + e[key], 0)

  return (
    <>
      <div className="heading">
        <h1>Finance ledger</h1>
        <Refresh onClick={portal.refresh} />
      </div>
      <Feedback portal={portal} />
      <section className="block-section">
        <h2>Seller payouts</h2>
        <p>
          One officer requests the payout. A different officer approves it. All disbursements are
          simulated.
        </p>
        {[...balances].map(([sellerId, amount]) => (
          <div className="heading border-t border-line py-3" key={sellerId}>
            <p>
              {sellerId} · <strong>{formatPhp(amount)}</strong>
            </p>
            <button
              className="btn primary"
              disabled={!!pending}
              onClick={() =>
                run('Creating batch…', async () => {
                  const batch = await request<Settlement>(actor, 'finance/settlements', { sellerId })
                  return batch.id + ' awaits a second Finance officer.'
                })
              }
            >
              Request payout
            </button>
          </div>
        ))}
        {batches.length > 0 && (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Batch</th>
                  <th>Seller</th>
                  <th>Payable</th>
                  <th>Requester</th>
                  <th>Approver</th>
                  <th>Release</th>
                </tr>
              </thead>
              <tbody>
                {batches.map((b) => (
                  <tr key={b.id}>
                    <td>{b.id}</td>
                    <td>{b.seller_id}</td>
                    <td>{formatPhp(b.total_centavos)}</td>
                    <td>{b.requested_by}</td>
                    <td>{b.approved_by || 'Pending'}</td>
                    <td>
                      {b.status === 'DISBURSED' ? (
                        <>
                          Disbursed<p className="muted">{b.provider_ref}</p>
                        </>
                      ) : b.requested_by === actor.id ? (
                        'Awaiting another officer'
                      ) : (
                        <button
                          disabled={!!pending}
                          className="btn primary"
                          onClick={() =>
                            run('Approving payout…', async () => {
                              const receipt = await request<{ providerRef: string }>(
                                actor,
                                'finance/settlements/' + b.id + '/approve',
                                {},
                              )
                              return (
                                'Disbursed ' + formatPhp(b.total_centavos) + ' · ' + receipt.providerRef
                              )
                            })
                          }
                        >
                          Approve and disburse
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {data && !entries.length && (
          <p className="muted">Verified payments will create seller balances here.</p>
        )}
      </section>
      <section className="block-section">
        <h2>Commission corrections</h2>
        {data && !adjustments ? (
          <p role="status">Restart the ShopNest server to enable commission corrections.</p>
        ) : (
          <p>
            Adjust the split before batching. The gross payment stays fixed. Another Finance officer must
            approve each change.
          </p>
        )}
        {adjustments && entries.some((e) => !e.settlement_id) && (
          <details>
            <summary>Request a correction</summary>
            <form
              className="mt-2 grid gap-3 sm:grid-cols-2"
              onSubmit={(e) => {
                e.preventDefault()
                const form = e.currentTarget
                const fields = new FormData(form)
                run('Saving request…', async () => {
                  await request(actor, 'finance/adjustments', {
                    orderId: fields.get('order'),
                    deltaCentavos: Math.round(Number(fields.get('delta')) * 100),
                    reason: fields.get('reason'),
                    reference: fields.get('reference'),
                  })
                  form.reset()
                  return 'Correction recorded for independent approval.'
                })
              }}
            >
              <label className="grid gap-1">
                Order
                <select name="order" required>
                  {entries
                    .filter((e) => !e.settlement_id)
                    .map((e) => (
                      <option key={e.order_id} value={e.order_id}>
                        {e.order_id.slice(0, 8)} · {e.seller_id} · {formatPhp(e.seller_payable)}
                      </option>
                    ))}
                </select>
              </label>
              <label className="grid gap-1">
                Change to seller share (±₱)
                <input name="delta" type="number" step="0.01" required />
              </label>
              <label className="grid gap-1">
                Reason
                <input name="reason" required maxLength={500} />
              </label>
              <label className="grid gap-1">
                Unique reference
                <input name="reference" required maxLength={128} />
              </label>
              <button className="btn dark justify-self-start" disabled={!!pending}>
                Submit for approval
              </button>
            </form>
          </details>
        )}
        {adjustments?.map((a) => (
          <div key={a.id} className="heading border-t border-line py-3">
            <div className="min-w-0">
              <strong>
                {a.reference} · {formatPhp(a.delta_centavos)}
              </strong>
              <p>{a.reason}</p>
              <p className="muted">
                {a.order_id} · Requested by {a.requested_by} ·{' '}
                {new Date(a.created_at * 1000).toLocaleString()}
              </p>
            </div>
            {a.approved_by ? (
              <p>Approved by {a.approved_by}</p>
            ) : actor.id === a.requested_by ? (
              <p>Awaiting another officer</p>
            ) : (
              <button
                className="btn dark"
                disabled={!!pending}
                onClick={() =>
                  run('Approving correction…', async () => {
                    await request(actor, 'finance/adjustments/' + a.id + '/approve', {})
                    return 'Correction applied to the seller balance.'
                  })
                }
              >
                Approve correction
              </button>
            )}
          </div>
        ))}
      </section>
      <section className="block-section">
        <h2>Payment reconciliation</h2>
        <p>10% base commission · Approved corrections included · No provider fees</p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Order / payment</th>
                <th>Seller</th>
                <th>Batch</th>
                <th>Gross</th>
                <th>Commission</th>
                <th>Seller share</th>
              </tr>
            </thead>
            <tbody>
              {entries.map((e) => (
                <tr key={e.order_id}>
                  <td>
                    {e.order_id}
                    <p className="muted">{e.payment_id}</p>
                  </td>
                  <td>{e.seller_id}</td>
                  <td>{e.settlement_id || 'Unbatched'}</td>
                  <td>{formatPhp(e.gross)}</td>
                  <td>{formatPhp(e.commission)}</td>
                  <td>{formatPhp(e.seller_payable)}</td>
                </tr>
              ))}
            </tbody>
            <tfoot>
              <tr>
                <th colSpan={3}>Total</th>
                <td>{formatPhp(total('gross'))}</td>
                <td>{formatPhp(total('commission'))}</td>
                <td>{formatPhp(total('seller_payable'))}</td>
              </tr>
            </tfoot>
          </table>
        </div>
      </section>
    </>
  )
}
