import { useCallback, useEffect, useState } from 'react';
import { Store, Package, Shield, Landmark, Bell } from 'lucide-react';
import { ACTORS, type Actor, type CatalogItem, type Order } from './types';
import { apiFetch } from './api';
import { BuyerStorefront } from './components/BuyerStorefront';
import { SellerHub } from './components/SellerHub';
import { OpsConsole } from './components/OpsConsole';
import { FinanceLedger } from './components/FinanceLedger';

export function App() {
  const [actor, setActor] = useState<Actor>(ACTORS[0]);
  const [catalog, setCatalog] = useState<CatalogItem[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [toast, setToast] = useState<{ msg: string; tone: 'ok' | 'err' } | null>(null);

  const showToast = useCallback((msg: string, tone: 'ok' | 'err' = 'ok') => {
    setToast({ msg, tone });
    setTimeout(() => setToast(null), 4500);
  }, []);

  const refresh = useCallback(async () => {
    const [catRes, ordRes] = await Promise.all([
      apiFetch<{ items: CatalogItem[] }>('/v1/catalog', actor),
      apiFetch<{ orders: Order[] }>('/v1/orders', actor),
    ]);
    if (catRes.status === 200) setCatalog(catRes.data.items);
    if (ordRes.status === 200) setOrders(ordRes.data.orders);
  }, [actor]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return (
    <div className="min-h-screen bg-[#FAF9F6] text-[#141413]">
      {/* Top Navigation */}
      <header className="sticky top-0 z-40 border-b border-[#E7E5E0] bg-[#FAF9F6]/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-6">
            <div className="flex items-center gap-2.5">
              <span className="inline-block h-2.5 w-2.5 bg-[#C84B31]" />
              <span className="font-serif text-2xl tracking-tight text-[#141413]">ShopNest</span>
            </div>

            <nav className="hidden items-center gap-1 sm:flex">
              <PortalPill
                active={actor.role === 'BUYER'}
                icon={<Store className="h-3.5 w-3.5" />}
                label="Buyer Storefront"
                onClick={() => setActor(ACTORS.find((a) => a.role === 'BUYER')!)}
              />
              <PortalPill
                active={actor.role === 'SELLER'}
                icon={<Package className="h-3.5 w-3.5" />}
                label="Seller Hub"
                onClick={() => setActor(ACTORS.find((a) => a.role === 'SELLER')!)}
              />
              <PortalPill
                active={actor.role === 'OPS'}
                icon={<Shield className="h-3.5 w-3.5" />}
                label="Operations"
                onClick={() => setActor(ACTORS.find((a) => a.role === 'OPS')!)}
              />
              <PortalPill
                active={actor.role === 'FINANCE'}
                icon={<Landmark className="h-3.5 w-3.5" />}
                label="Finance Ledger"
                onClick={() => setActor(ACTORS.find((a) => a.role === 'FINANCE')!)}
              />
            </nav>
          </div>

          <div className="flex items-center gap-3">
            <label htmlFor="actor-select" className="sr-only">
              Switch Active Account
            </label>
            <select
              id="actor-select"
              value={actor.id}
              onChange={(e) => {
                const next = ACTORS.find((a) => a.id === e.target.value);
                if (next) setActor(next);
              }}
              className="border border-[#E7E5E0] bg-white px-3 py-1.5 text-xs font-medium text-[#141413] focus:border-[#141413] focus:outline-none"
            >
              {ACTORS.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.name}
                </option>
              ))}
            </select>
          </div>
        </div>
      </header>

      {/* Toast Notification */}
      {toast && (
        <div className="fixed bottom-5 right-5 z-50 flex max-w-md items-center gap-2.5 border border-[#E7E5E0] bg-[#141413] px-4 py-3 text-sm text-white shadow-lg">
          <Bell className={`h-4 w-4 shrink-0 ${toast.tone === 'err' ? 'text-[#C84B31]' : 'text-[#15803D]'}`} />
          <span>{toast.msg}</span>
        </div>
      )}

      {/* Main Content */}
      <main className="mx-auto max-w-6xl px-6 py-10">
        {actor.role === 'BUYER' && (
          <BuyerStorefront
            actor={actor}
            catalog={catalog}
            orders={orders}
            onRefresh={refresh}
            onToast={showToast}
          />
        )}
        {actor.role === 'SELLER' && (
          <SellerHub
            actor={actor}
            catalog={catalog}
            orders={orders}
            onRefresh={refresh}
            onToast={showToast}
          />
        )}
        {actor.role === 'OPS' && (
          <OpsConsole actor={actor} onRefresh={refresh} onToast={showToast} />
        )}
        {actor.role === 'FINANCE' && <FinanceLedger actor={actor} onToast={showToast} />}
      </main>
    </div>
  );
}

function PortalPill({
  active,
  icon,
  label,
  onClick,
}: {
  active: boolean;
  icon: React.ReactNode;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={`inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium transition-colors ${
        active
          ? 'bg-[#141413] text-white'
          : 'text-[#57534E] hover:bg-[#F3F1EC] hover:text-[#141413]'
      }`}
    >
      {icon}
      {label}
    </button>
  );
}

export default App;
