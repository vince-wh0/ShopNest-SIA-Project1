import { useState } from 'react'
import { Store, Package, Shield, Landmark, ShoppingBag, ChevronDown } from 'lucide-react'
import { ACTORS } from './types'
import { SellerHub } from './components/SellerHub'
import { OpsConsole } from './components/OpsConsole'
import { FinanceLedger } from './components/FinanceLedger'
import { BuyerStorefront } from './components/BuyerStorefront'

const portals = [
  ['BUYER', 'Shop', Store, BuyerStorefront],
  ['SELLER', 'Seller', Package, SellerHub],
  ['OPS', 'Operations', Shield, OpsConsole],
  ['FINANCE', 'Finance', Landmark, FinanceLedger],
] as const

function initialActor() {
  try {
    const saved = sessionStorage.getItem('account')
    return ACTORS.find((a) => a.id === saved) ?? ACTORS[0]
  } catch {
    return ACTORS[0]
  }
}

export function App() {
  const [actor, setActor] = useState(initialActor)
  const name = actor.name.split(' (')[0]
  const initials = name
    .split(' ')
    .filter((word) => word !== '&')
    .slice(0, 2)
    .map((word) => word[0])
    .join('')
  const Portal = portals.find(([role]) => role === actor.role)![3]
  function change(id: string) {
    try {
      sessionStorage.setItem('account', id)
    } catch {
      // Storage is optional. React still keeps the selection for this page.
    }
    history.replaceState(null, '', '/')
    setActor(ACTORS.find((a) => a.id === id)!)
    window.scrollTo(0, 0)
  }
  return (
    <>
      <header className="border-b border-line bg-panel">
        <div className="shell flex flex-wrap items-center justify-between gap-x-3 py-3">
          <div className="flex items-center gap-1 font-serif text-[1.7rem] leading-tight sm:gap-2 sm:text-[2.1rem]">
            <span className="grid size-8 place-items-center rounded-[10px] bg-brand text-on-brand">
              <ShoppingBag aria-hidden size={20} />
            </span>
            ShopNest
          </div>
          <nav
            aria-label="Demo portals"
            className="order-last flex w-full flex-wrap justify-between gap-1 pt-2 lg:order-none lg:w-auto lg:pt-0"
          >
            {portals.map(([role, label, Icon]) => (
              <button
                key={role}
                aria-current={actor.role === role ? 'page' : undefined}
                onClick={() => {
                  if (actor.role !== role) change(ACTORS.find((a) => a.role === role)!.id)
                }}
                className="nav-link"
              >
                <Icon size={17} aria-hidden />
                {label}
              </button>
            ))}
          </nav>
          <label className="account">
            <span className="sr-only">Switch demo account</span>
            <span className="avatar" aria-hidden>
              {initials}
            </span>
            <span className="truncate" aria-hidden>
              {name}
            </span>
            <ChevronDown aria-hidden size={16} className="shrink-0 text-muted" />
            <select
              value={actor.id}
              onChange={(e) => change(e.target.value)}
              className="absolute inset-0 size-full opacity-0"
            >
              {portals.map(([role, label]) => (
                <optgroup key={role} label={label}>
                  {ACTORS.filter((a) => a.role === role).map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.name.split(' (')[0]}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
          </label>
        </div>
      </header>
      <main className="shell py-6 md:py-9">
        <Portal actor={actor} key={actor.id} />
      </main>
      <footer className="shell border-t border-line py-6 text-sm text-muted">
        ShopNest classroom demo · Fictional accounts, payments and payouts
      </footer>
    </>
  )
}
