import { useState } from 'react'
import { request, usePortal } from '../api'
import {
  ACTORS,
  formatPhp,
  type Actor,
  type Order,
  type OpsException,
  type OutboxEvent,
  type NotificationItem,
} from '../types'
import { Feedback, Refresh } from './Shared'

function readOps(actor: Actor) {
  return request<{
    orders: Order[]
    exceptions: OpsException[]
    outbox: OutboxEvent[]
    notifications: NotificationItem[]
    brokerDown: boolean
    sinkFailing: boolean
  }>(actor, 'ops/overview')
}
export function OpsConsole({ actor }: { actor: Actor }) {
  const portal = usePortal(actor, readOps)
  const { run, pending, data } = portal
  const [query, setQuery] = useState('')
  const [log, setLog] = useState<string[]>([])
  const rows = data?.orders.filter((o) =>
    [o.orderId, o.buyer, o.sku, o.paymentId, o.settlementId, o.providerRef]
      .join(' ')
      .toLowerCase()
      .includes(query.trim().toLowerCase()),
  )
  function probe(action: () => Promise<string>) {
    run('Running test…', async () => {
      const line = await action()
      setLog((prev) => [line, ...prev].slice(0, 8))
      return line
    })
  }
  async function race() {
    const { items } = await request<{ items: { sku: string; available: number }[] }>(actor, 'catalog')
    if (items.find((i) => i.sku === 'SN-001')?.available !== 1)
      return 'TC02 requires exactly one unit of SN-001. Check seller stock.'
    const codes = await Promise.all(
      ACTORS.slice(0, 2).map(
        async (buyer) =>
          (
            await fetch('/v1/orders', {
              method: 'POST',
              headers: {
                Authorization: 'Bearer ' + buyer.token,
                'Idempotency-Key': crypto.randomUUID(),
                'Content-Type': 'application/json',
              },
              body: JSON.stringify({ sku: 'SN-001', quantity: 1 }),
            })
          ).status,
      ),
    )
    return (
      'TC02 · ' +
      codes.join(' / ') +
      (codes.includes(201) && codes.includes(409)
        ? ' · One reservation succeeded.'
        : ' · Unexpected result. Check stock.')
    )
  }
  async function signature() {
    const response = await fetch('/v1/webhooks/paymongo', {
      method: 'POST',
      body: '{}',
      headers: { 'X-ShopNest-Fixture-Signature': 'invalid-fixture' },
    })
    return (
      'TC04 · HTTP ' +
      response.status +
      (response.status === 401 ? ' · Invalid signature rejected.' : ' · Unexpected response.')
    )
  }
  return (
    <>
      <div className="heading">
        <h1>Operations</h1>
        <Refresh onClick={portal.refresh} />
      </div>
      <Feedback portal={portal} />
      {data && (
        <>
          <section className="block-section">
            <h2>Exception queue</h2>
            {!data.exceptions.length ? (
              <p>No payment exceptions or disputes.</p>
            ) : (
              data.exceptions.map((exc) => (
                <article className="border-t border-line py-4" key={exc.id}>
                  <strong>{exc.reason}</strong>
                  <p className="muted">
                    {exc.id} · Order {exc.order_id} · {exc.payment_id} ·{' '}
                    {new Date(exc.created_at * 1000).toLocaleString()}
                  </p>
                  {exc.status === 'OPEN' ? (
                    <form
                      className="mt-3 flex flex-wrap gap-3"
                      onSubmit={(e) => {
                        e.preventDefault()
                        const note = new FormData(e.currentTarget).get('note')
                        run('Saving decision…', async () => {
                          await request(actor, 'ops/exceptions/' + exc.id + '/resolve', { note })
                          return 'Review closed. Payment and stock are unchanged.'
                        })
                      }}
                    >
                      <input
                        name="note"
                        aria-label={'Resolution for ' + exc.id}
                        required
                        maxLength={500}
                        className="grow"
                        placeholder="Record decision and reference"
                      />
                      <button disabled={!!pending} className="btn dark">
                        Close review
                      </button>
                    </form>
                  ) : (
                    <p>
                      Resolved by {exc.resolved_by} · {exc.resolution_note}
                    </p>
                  )}
                </article>
              ))
            )}
          </section>
          <section className="block-section">
            <div className="heading">
              <h2>Order trace</h2>
              <input
                type="search"
                aria-label="Find order"
                placeholder="Order, SKU or reference"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
            </div>
            {!rows?.length ? (
              <p>No matching orders.</p>
            ) : (
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>Order / buyer</th>
                      <th>Amount</th>
                      <th>Order status</th>
                      <th>Payment</th>
                      <th>Shipment</th>
                      <th>Payout</th>
                    </tr>
                  </thead>
                  <tbody>
                    {rows.map((o) => (
                      <tr key={o.orderId}>
                        <td>
                          {o.orderId}
                          <p className="muted">
                            {o.sku} · {o.buyer}
                          </p>
                        </td>
                        <td>{formatPhp(o.amountCentavos)}</td>
                        <td>{o.status}</td>
                        <td>
                          {o.paymentResult || 'Awaiting payment'}
                          <p className="muted">{o.paymentId}</p>
                        </td>
                        <td>{o.shipmentStatus || '—'}</td>
                        <td>
                          {o.settlementId || '—'}
                          <p className="muted">{o.providerRef}</p>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
          <section className="block-section">
            <h2>Fault lab</h2>
            <p>TC02 uses the last unit of SN-001. The outage controls affect all demo accounts.</p>
            <div className="flex flex-wrap gap-2">
              <button disabled={!!pending} className="btn" onClick={() => probe(race)}>
                TC02 · Race for last unit
              </button>
              <button disabled={!!pending} className="btn" onClick={() => probe(signature)}>
                TC04 · Invalid signature
              </button>
              {(['broker', 'sink'] as const).map((kind) => {
                const down = kind === 'broker' ? data.brokerDown : data.sinkFailing
                return (
                  <button
                    key={kind}
                    disabled={!!pending}
                    className={'btn ' + (down ? 'primary' : '')}
                    onClick={() =>
                      probe(async () => {
                        await request(actor, 'fault-lab/' + kind + '-toggle', { down: !down })
                        return (
                          (kind === 'broker' ? 'Broker relay' : 'Notification sink') +
                          (down ? ' restored.' : ' paused.')
                        )
                      })
                    }
                  >
                    {kind === 'broker' ? 'TC06' : 'TC07'} · {down ? 'Restore' : 'Pause'}{' '}
                    {kind === 'broker' ? 'broker relay' : 'notification sink'}
                  </button>
                )
              })}
            </div>
            {log.map((line, i) => (
              <p key={i} className="muted">
                {line}
              </p>
            ))}
            <h3 className="font-semibold">Recent events and notifications</h3>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Event</th>
                    <th>Order</th>
                    <th>Attempts</th>
                    <th>Delivery</th>
                  </tr>
                </thead>
                <tbody>
                  {data.outbox.map((e) => (
                    <tr key={e.event_key}>
                      <td>{e.kind}</td>
                      <td>{e.order_id}</td>
                      <td>{e.attempts}</td>
                      <td>
                        {data.notifications.some((n) => n.event_key === e.event_key)
                          ? 'Notification sent'
                          : e.delivered
                            ? 'Processed'
                            : e.failed
                              ? 'Retry paused'
                              : 'Queued'}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </>
  )
}
