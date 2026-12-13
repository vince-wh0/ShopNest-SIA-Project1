import { useEffect, useRef, useState } from 'react'
import * as Dialog from '@radix-ui/react-dialog'
import { ArrowRight, CheckCircle2, Clock, Package, Search, X } from 'lucide-react'
import { readShop, request, usePortal } from '../api'
import { ACTORS, formatPhp, type Actor, type Order } from '../types'
import { Feedback } from './Shared'

function maker(sellerId: string) {
  return ACTORS.find((actor) => actor.role === 'SELLER' && actor.id === sellerId)?.name ?? sellerId
}

function status(order: Order, seconds: number) {
  if (order.paymentResult === 'PAYMENT_REVIEW')
    return order.reviewStatus === 'RESOLVED' ? 'Payment review closed' : 'Payment under review'
  if (order.status === 'CONFIRMED')
    return order.shipmentStatus === 'DELIVERED'
      ? 'Delivered'
      : order.shipmentStatus === 'SHIPPED'
        ? 'In transit'
        : 'Payment confirmed'
  if (order.paymentResult === 'VERIFIED') return 'Payment verified · confirming order'
  return seconds <= 0 || order.status === 'EXPIRED' ? 'Reservation expired' : 'Awaiting payment'
}

function Progress({ order }: { order: Order }) {
  if (order.status === 'EXPIRED' || order.paymentResult === 'PAYMENT_REVIEW') return null
  const current =
    order.shipmentStatus === 'DELIVERED'
      ? 3
      : order.shipmentStatus === 'SHIPPED'
        ? 2
        : order.paymentResult === 'VERIFIED' || order.status === 'CONFIRMED'
          ? 1
          : 0
  return (
    <ol aria-label="Order progress" className="my-4 flex gap-1 text-xs sm:text-sm">
      {['Reserved', 'Paid', 'Shipped', 'Delivered'].map((step, i) => (
        <li
          key={step}
          aria-current={i === current ? 'step' : undefined}
          className={
            'flex-1 border-t-4 pt-2 ' +
            (i <= current ? 'border-success text-success' : 'border-line text-muted')
          }
        >
          {step}
        </li>
      ))}
    </ol>
  )
}

export function BuyerStorefront({ actor }: { actor: Actor }) {
  const portal = usePortal(actor, readShop)
  const { data, pending, run, refresh } = portal
  const [ordersView, setOrdersView] = useState(false)
  const [category, setCategory] = useState('All')
  const [query, setQuery] = useState('')
  const [now, setNow] = useState(() => Date.now() / 1000)
  const [checkout, setCheckout] = useState(() => new URLSearchParams(location.search).get('checkout'))
  const [quantity, setQuantity] = useState<Record<string, number>>({})
  const keys = useRef(new Map<string, string>())
  const trigger = useRef<HTMLElement | null>(null)
  const ordersToggle = useRef<HTMLButtonElement>(null)
  const orders = data?.orders ?? []
  const items = data?.items ?? []
  const shown = items.filter(
    (item) =>
      (category === 'All' || item.category === category) &&
      [item.title, item.description, item.sku, maker(item.sellerId)]
        .join(' ')
        .toLowerCase()
        .includes(query.trim().toLowerCase()),
  )
  const active = orders.find((o) => o.orderId === checkout)
  const remaining = (order: Order) => Math.max(0, Math.ceil(order.expiresAt - now))
  const payable = (order: Order) =>
    order.status === 'PENDING_PAYMENT' && !order.paymentResult && remaining(order) > 0
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now() / 1000), 1000)
    return () => clearInterval(timer)
  }, [])
  useEffect(() => {
    if (!data) return
    const deadline = Math.min(
      ...data.orders
        .filter(
          (o) => o.status === 'PENDING_PAYMENT' && !o.paymentResult && o.expiresAt > Date.now() / 1000,
        )
        .map((o) => o.expiresAt),
    )
    if (!Number.isFinite(deadline)) return
    const timer = setTimeout(refresh, Math.max(0, deadline * 1000 - Date.now() + 100))
    return () => clearTimeout(timer)
  }, [data, refresh])

  function open(order: Order) {
    setNow(Date.now() / 1000)
    history.replaceState(null, '', order.checkoutUrl)
    setCheckout(order.orderId)
  }
  function close() {
    history.replaceState(null, '', '/')
    setCheckout(null)
  }
  function reserve(sku: string, count: number) {
    trigger.current = document.activeElement as HTMLElement
    const purchase = sku + '-' + count
    const key = keys.current.get(purchase) ?? crypto.randomUUID()
    keys.current.set(purchase, key)
    run('Reserving stock…', async () => {
      const order = await request<Order>(actor, 'orders', { sku, quantity: count }, 'POST', key)
      keys.current.delete(purchase)
      open(order)
    })
  }
  function pay(mode: string) {
    run('Verifying payment…', async () => {
      await request(actor, 'payments/simulate-checkout', { orderId: checkout, mode })
    })
  }

  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1>
            {ordersView ? (
              'Your orders'
            ) : (
              <>
                The local <em className="text-brand">market</em>
              </>
            )}
          </h1>
          {!ordersView && (
            <p className="mt-2 text-muted">
              Small-batch goods from independent makers across the Philippines.
            </p>
          )}
        </div>
        <button
          ref={ordersToggle}
          className="btn"
          onClick={() => {
            setOrdersView(!ordersView)
            refresh()
          }}
        >
          <Package size={18} />
          {ordersView ? (
            'Continue shopping'
          ) : (
            <>
              My orders <span className="order-count">{orders.length}</span>
            </>
          )}
        </button>
      </div>
      {!checkout && <Feedback portal={portal} />}
      {ordersView ? (
        <section className="mt-8">
          {data && !orders.length && <p>Your orders will appear here after you reserve an item.</p>}
          {orders.map((order) => (
            <article key={order.orderId} className="border-t border-line py-6">
              <div className="flex flex-wrap justify-between gap-4">
                <div>
                  <h2>
                    {order.productTitle} × {order.quantity}
                  </h2>
                  <p className="muted">
                    Order {order.orderId} · {formatPhp(order.amountCentavos)}
                  </p>
                </div>
                <strong>{status(order, remaining(order))}</strong>
              </div>
              <Progress order={order} />
              {order.paymentResult === 'PAYMENT_REVIEW' && (
                <p className="notice">
                  Your payment could not be matched. Please contact Operations before paying again.
                </p>
              )}
              {order.paymentId && <p className="muted">Payment reference {order.paymentId}</p>}
              {!!order.notices && (
                <p className="muted">
                  {order.notices} order {order.notices === 1 ? 'notification' : 'notifications'}{' '}
                  delivered
                </p>
              )}
              {payable(order) && (
                <button
                  className="btn primary mt-3"
                  onClick={(e) => {
                    trigger.current = e.currentTarget
                    open(order)
                  }}
                >
                  Resume checkout · {remaining(order)}s
                </button>
              )}
              {order.dispute ? (
                <p className="mt-3">Dispute {order.dispute.toLowerCase()}</p>
              ) : (
                <details className="mt-3">
                  <summary>Report an issue</summary>
                  <form
                    className="mt-2 flex flex-wrap gap-2"
                    onSubmit={(e) => {
                      e.preventDefault()
                      const reason = new FormData(e.currentTarget).get('reason')
                      run('Sending report…', async () => {
                        await request(actor, 'orders/' + order.orderId + '/disputes', { reason })
                        return 'Your report was sent to Operations.'
                      })
                    }}
                  >
                    <input
                      name="reason"
                      aria-label="Issue description"
                      placeholder="What happened?"
                      required
                      maxLength={500}
                      className="grow"
                    />
                    <button className="btn" disabled={!!pending}>
                      Send report
                    </button>
                  </form>
                </details>
              )}
            </article>
          ))}
        </section>
      ) : (
        <>
          <div className="catalog-tools">
            <div className="categories" role="group" aria-label="Product category">
              {['All', ...new Set(items.map((i) => i.category))].map((c) => (
                <button
                  key={c}
                  className="filter"
                  aria-pressed={category === c}
                  onClick={() => setCategory(c)}
                >
                  {c}
                </button>
              ))}
            </div>
            <label className="catalog-search relative">
              <Search
                className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-muted"
                size={18}
              />
              <input
                type="search"
                aria-label="Search products"
                placeholder="Search products or makers"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                className="w-full pl-10!"
              />
            </label>
          </div>
          <p className="sr-only" role="status">
            {data && `${shown.length} products found`}
          </p>
          {data && !shown.length && (
            <p>
              No products found.{' '}
              <button
                className="underline"
                onClick={() => {
                  setQuery('')
                  setCategory('All')
                }}
              >
                Clear filters
              </button>
            </p>
          )}
          <div className="grid gap-x-6 gap-y-10 sm:grid-cols-2 lg:grid-cols-3">
            {shown.map((item) => {
              const count = Math.min(quantity[item.sku] ?? 1, item.available || 1)
              return (
                <article key={item.sku} className="flex min-w-0 flex-col">
                  <img
                    src={item.imageUrl}
                    alt={item.title}
                    className="aspect-[4/3] w-full rounded-2xl bg-well object-cover"
                  />
                  <div className="mt-4 flex flex-wrap items-baseline justify-between gap-x-3 text-sm text-muted">
                    <span>{maker(item.sellerId)}</span>
                    <span className={item.available === 1 ? 'font-semibold text-brand' : ''}>
                      {item.available === 0
                        ? 'Sold out'
                        : item.available === 1
                          ? '1 left'
                          : item.available + ' in stock'}
                    </span>
                  </div>
                  <h2 className="my-1">{item.title}</h2>
                  <p className="mb-4 grow text-[0.9375rem] leading-normal text-muted">
                    {item.description}
                  </p>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div aria-live="polite">
                      <strong className="text-lg font-semibold tracking-tight">
                        {formatPhp(item.unitCentavos * count)}
                      </strong>
                      {count > 1 && (
                        <p className="text-xs text-muted">{formatPhp(item.unitCentavos)} each</p>
                      )}
                    </div>
                    <div className="flex gap-2">
                      {item.available > 1 && (
                        <select
                          className="quantity"
                          aria-label={'Quantity for ' + item.title}
                          value={count}
                          onChange={(e) =>
                            setQuantity({ ...quantity, [item.sku]: Number(e.target.value) })
                          }
                        >
                          {Array.from({ length: Math.min(100, item.available) }, (_, i) => (
                            <option key={i}>{i + 1}</option>
                          ))}
                        </select>
                      )}
                      <button
                        className="btn primary"
                        disabled={!!pending || !item.available}
                        onClick={() => reserve(item.sku, count)}
                      >
                        {item.available ? 'Buy now' : 'Sold out'}{' '}
                        {!!item.available && <ArrowRight size={16} />}
                      </button>
                    </div>
                  </div>
                </article>
              )
            })}
          </div>
        </>
      )}
      <Dialog.Root
        open={!!checkout}
        onOpenChange={(value) => {
          if (!value && !pending) close()
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="fixed inset-0 bg-black/45" />
          <Dialog.Content
            onCloseAutoFocus={(e) => {
              e.preventDefault()
              const target = trigger.current
              if (target?.isConnected && !target.matches(':disabled')) target.focus()
              else ordersToggle.current?.focus()
            }}
            className="dialog"
          >
            <Dialog.Close
              disabled={!!pending}
              className="absolute right-2 top-2 grid size-11 place-items-center"
              aria-label="Close checkout"
            >
              <X size={19} />
            </Dialog.Close>
            <Dialog.Title className="pr-8">
              {active && !payable(active) ? status(active, remaining(active)) : 'Checkout'}
            </Dialog.Title>
            <Dialog.Description className="muted">
              PayMongo simulator · No real charges
            </Dialog.Description>
            <Feedback portal={portal} />
            {data && !active && !pending && (
              <p className="my-5">This checkout is unavailable for your account.</p>
            )}
            {active && (
              <>
                <div className="my-5 border-y border-line py-5">
                  <p className="font-semibold">
                    {active.productTitle} × {active.quantity}
                  </p>
                  <p className="muted">Order {active.orderId.slice(0, 8)}</p>
                  <div className="mt-3 flex justify-between">
                    <span>Total</span>
                    <strong>{formatPhp(active.amountCentavos)}</strong>
                  </div>
                </div>
                {payable(active) ? (
                  <>
                    <p className="mb-4 flex items-center gap-2 text-sm">
                      <Clock size={16} /> Reserved for {remaining(active)}s
                    </p>
                    <button
                      disabled={!!pending}
                      className="btn primary w-full"
                      onClick={() => pay('EXACT')}
                    >
                      {pending || 'Pay ' + formatPhp(active.amountCentavos) + ' via GCash'}
                    </button>
                    <details className="mt-4">
                      <summary>Test payment scenarios</summary>
                      <div className="mt-2 grid gap-2">
                        <button className="btn" disabled={!!pending} onClick={() => pay('WRONG_AMOUNT')}>
                          Simulate wrong amount
                        </button>
                        <button className="btn" disabled={!!pending} onClick={() => pay('EXPIRE_FIRST')}>
                          Simulate late payment
                        </button>
                      </div>
                    </details>
                  </>
                ) : (
                  <>
                    {active.paymentResult === 'VERIFIED' && (
                      <p className="flex items-center gap-2 text-success">
                        <CheckCircle2 size={20} /> Payment received
                      </p>
                    )}
                    {active.paymentResult === 'PAYMENT_REVIEW' && (
                      <p>Operations will review this payment. Please do not pay again.</p>
                    )}
                    <Progress order={active} />
                    <button
                      className="btn primary mt-4 w-full"
                      onClick={() => {
                        close()
                        setOrdersView(true)
                        window.scrollTo(0, 0)
                      }}
                    >
                      View my orders
                    </button>
                  </>
                )}
              </>
            )}
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
    </>
  )
}
