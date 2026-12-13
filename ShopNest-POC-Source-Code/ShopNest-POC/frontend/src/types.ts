export type Role = 'BUYER' | 'SELLER' | 'OPS' | 'FINANCE'

export interface Actor {
  id: string
  name: string
  role: Role
  token?: string
}

export const ACTORS: Actor[] = [
  { id: 'alex', name: 'Alex Reyes (Buyer)', role: 'BUYER', token: 'fixture-buyer-alex' },
  { id: 'sam', name: 'Sam Cruz (Buyer)', role: 'BUYER', token: 'fixture-buyer-sam' },
  { id: 'seller-kape', name: 'Kape & Cacao Co.', role: 'SELLER' },
  { id: 'seller-habi', name: 'Habi & Leather Studio', role: 'SELLER' },
  { id: 'ops-1', name: 'Marco Santos (Operations)', role: 'OPS' },
  { id: 'fin-1', name: 'Elena Lim (Finance Officer)', role: 'FINANCE' },
  { id: 'fin-2', name: 'Rafael Tan (Finance Approver)', role: 'FINANCE' },
]

export interface CatalogItem {
  sku: string
  sellerId: string
  title: string
  category: string
  description: string
  imageUrl: string
  unitCentavos: number
  available: number
}

export interface Order {
  orderId: string
  sku: string
  quantity: number
  amountCentavos: number
  currency: string
  status: 'PENDING_PAYMENT' | 'EXPIRED' | 'CONFIRMED'
  shipmentStatus: string | null
  shipmentSequence: number
  expiresAt: number
  checkoutUrl: string
  payoutStatus?: string
  providerRef?: string
  reviewStatus?: string
  notices?: number
  dispute?: string
  buyer?: string
  sellerId?: string
  productTitle?: string
  imageUrl?: string
  paymentId?: string | null
  paymentResult?: string | null
  commissionCentavos?: number | null
  sellerPayableCentavos?: number | null
  settlementId?: string | null
}

export interface OpsException {
  id: string
  order_id: string
  payment_id: string
  reason: string
  status: 'OPEN' | 'RESOLVED'
  resolved_by: string | null
  resolution_note: string | null
  created_at: number
}

export interface OutboxEvent {
  id: number
  event_key: string
  kind: string
  order_id: string
  attempts: number
  failed?: boolean
  delivered: number
}

export interface NotificationItem {
  event_key: string
  order_id: string
  kind: string
}

export interface LedgerEntry {
  order_id: string
  payment_id: string
  gross: number
  commission: number
  seller_payable: number
  settlement_id: string | null
  sku: string
  buyer: string
  seller_id: string
  product_title: string
}

export interface Settlement {
  id: string
  seller_id: string
  total_centavos: number
  status: 'PENDING_APPROVAL' | 'APPROVED' | 'DISBURSED'
  requested_by: string
  approved_by: string | null
  provider_ref: string | null
  created_at: number
}

export function formatPhp(centavos: number): string {
  return new Intl.NumberFormat('en-PH', {
    style: 'currency',
    currency: 'PHP',
    minimumFractionDigits: 2,
  }).format(centavos / 100)
}
