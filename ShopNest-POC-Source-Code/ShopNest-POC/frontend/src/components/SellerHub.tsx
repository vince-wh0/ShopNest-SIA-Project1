import { useState } from 'react'
import { readShop, request, usePortal } from '../api'
import { formatPhp, type Actor, type CatalogItem } from '../types'
import { Feedback, Refresh } from './Shared'

export function SellerHub({ actor }: { actor: Actor }) {
  const portal = usePortal(actor, readShop)
  const { data, pending, run } = portal
  const [drafts, setDrafts] = useState<
    Record<string, { stock: string; price: string; expectedAvailable: number }>
  >({})
  const orders = data?.orders.filter((o) => o.status === 'CONFIRMED') ?? []
  function save(item: CatalogItem) {
    const draft = drafts[item.sku]
    run('Saving listing…', async () => {
      await request(
        actor,
        'seller/listings/' + item.sku,
        {
          unitCentavos: Math.round(Number(draft.price) * 100),
          available: Number(draft.stock),
          expectedAvailable: draft.expectedAvailable,
        },
        'PATCH',
      )
      discard(item.sku)
      return 'Listing updated for ' + item.title + '.'
    })
  }
  function discard(sku: string) {
    setDrafts((prev) => {
      const next = { ...prev }
      delete next[sku]
      return next
    })
  }
  return (
    <>
      <div className="heading">
        <h1>{actor.name}</h1>
        <Refresh onClick={portal.refresh} />
      </div>
      <Feedback portal={portal} />
      <section className="block-section">
        <h2>Stock and pricing</h2>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Product</th>
                <th>Unit price (₱)</th>
                <th>Available</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {data?.items
                .filter((i) => i.sellerId === actor.id)
                .map((item) => {
                  const { sku } = item
                  const draft = drafts[sku] ?? {
                    stock: String(item.available),
                    price: (item.unitCentavos / 100).toFixed(2),
                    expectedAvailable: item.available,
                  }
                  const form = 'listing-' + sku
                  return (
                    <tr key={sku}>
                      <td>
                        <strong>{item.title}</strong>
                        <p className="muted">{sku}</p>
                      </td>
                      <td>
                        <input
                          aria-label={'Price for ' + sku}
                          form={form}
                          type="number"
                          required
                          min=".01"
                          step=".01"
                          className="w-32"
                          value={draft.price}
                          disabled={!!pending}
                          onChange={(e) =>
                            setDrafts({ ...drafts, [sku]: { ...draft, price: e.target.value } })
                          }
                        />
                      </td>
                      <td>
                        <input
                          aria-label={'Stock for ' + sku}
                          form={form}
                          type="number"
                          required
                          min="0"
                          className="w-24"
                          value={draft.stock}
                          disabled={!!pending}
                          onChange={(e) =>
                            setDrafts({ ...drafts, [sku]: { ...draft, stock: e.target.value } })
                          }
                        />
                      </td>
                      <td>
                        <form
                          id={form}
                          className="flex gap-2"
                          onSubmit={(e) => {
                            e.preventDefault()
                            save(item)
                          }}
                        >
                          <button disabled={!!pending || !drafts[sku]} className="btn dark">
                            Save
                          </button>
                          {drafts[sku] && (
                            <button type="button" onClick={() => discard(sku)}>
                              Reset
                            </button>
                          )}
                        </form>
                      </td>
                    </tr>
                  )
                })}
            </tbody>
          </table>
        </div>
      </section>
      <section className="block-section">
        <div className="heading">
          <h2>Verified orders</h2>
          <p>
            Net sales{' '}
            <strong>
              {formatPhp(orders.reduce((total, o) => total + (o.sellerPayableCentavos ?? 0), 0))}
            </strong>
          </p>
        </div>
        {data && !orders.length ? (
          <p>Orders appear here once payment and stock are confirmed.</p>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Gross</th>
                  <th>Commission</th>
                  <th>Payable</th>
                  <th>Payout</th>
                  <th>Shipment</th>
                </tr>
              </thead>
              <tbody>
                {orders.map((o) => {
                  const next = o.shipmentStatus ? 'DELIVERED' : 'SHIPPED'
                  return (
                    <tr key={o.orderId}>
                      <td>
                        {o.productTitle} × {o.quantity}
                        <p className="muted">
                          {o.orderId.slice(0, 8)} · {o.buyer}
                        </p>
                      </td>
                      <td>{formatPhp(o.amountCentavos)}</td>
                      <td>{formatPhp(o.commissionCentavos ?? 0)}</td>
                      <td>{formatPhp(o.sellerPayableCentavos ?? 0)}</td>
                      <td>
                        {o.payoutStatus?.replaceAll('_', ' ') || 'Unbatched'}
                        <p className="muted">{o.providerRef || o.settlementId}</p>
                      </td>
                      <td>
                        {o.shipmentStatus === 'DELIVERED' ? (
                          'Delivered'
                        ) : (
                          <button
                            className="btn primary"
                            disabled={!!pending}
                            onClick={() =>
                              run('Updating shipment…', async () => {
                                await request(actor, 'orders/' + o.orderId + '/dispatch', {
                                  status: next,
                                  sequence: (o.shipmentSequence ?? 0) + 1,
                                })
                                return (
                                  'Order ' +
                                  o.orderId.slice(0, 8) +
                                  ' marked ' +
                                  next.toLowerCase() +
                                  '.'
                                )
                              })
                            }
                          >
                            {o.shipmentStatus ? 'Mark delivered' : 'Dispatch'}
                          </button>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  )
}
