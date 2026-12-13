import { useCallback, useEffect, useRef, useState } from 'react'
import type { Actor, CatalogItem, Order } from './types'

export async function request<T>(
  actor: Actor,
  path: string,
  body?: object,
  method = 'POST',
  key?: string,
): Promise<T> {
  const response = await fetch('/v1/' + path, {
    method: body ? method : 'GET',
    headers: {
      Authorization: 'Bearer ' + (actor.token ?? 'fixture-' + actor.id),
      'Content-Type': 'application/json',
      ...(key && { 'Idempotency-Key': key }),
    },
    body: JSON.stringify(body),
    signal: AbortSignal.timeout(12000),
  })
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || 'Request failed')
  return result
}

function describe(error: unknown) {
  return error instanceof Error && error.name === 'Error'
    ? error.message
    : 'Connection interrupted. Refresh to check the latest status before retrying.'
}

// Each portal is keyed by actor. Ignore late refreshes after a newer request.
export function usePortal<T>(actor: Actor, read: (actor: Actor) => Promise<T>) {
  const [data, setData] = useState<T>()
  const [error, setError] = useState('')
  const [pending, setPending] = useState('')
  const [message, setMessage] = useState('')
  const generation = useRef(0)
  const locked = useRef(false)
  const refresh = useCallback(async () => {
    const id = ++generation.current
    try {
      const next = await read(actor)
      if (id === generation.current) {
        setData(next)
        setError('')
      }
    } catch (e) {
      if (id === generation.current) setError(describe(e))
    }
  }, [actor, read])

  useEffect(() => {
    const initial = setTimeout(refresh, 0)
    const timer = setInterval(() => {
      if (!document.hidden && !locked.current) refresh()
    }, 5000)
    return () => {
      clearInterval(timer)
      clearTimeout(initial)
    }
  }, [refresh])

  async function run(label: string, action: () => Promise<string | void>) {
    if (locked.current) return
    locked.current = true
    setPending(label)
    setMessage('')
    try {
      const result = await action()
      await refresh()
      setMessage(result || '')
    } catch (e) {
      setError(describe(e))
      setMessage('')
    } finally {
      locked.current = false
      setPending('')
    }
  }
  return { data, pending, refresh, run, message, error }
}
export async function readShop(actor: Actor) {
  const [catalog, orders] = await Promise.all([
    request<{ items: CatalogItem[] }>(actor, 'catalog'),
    request<{ orders: Order[] }>(actor, 'orders'),
  ])
  return { items: catalog.items, orders: orders.orders }
}
