import { RefreshCw } from 'lucide-react'

export function Feedback({
  portal,
}: {
  portal: { pending: string; error: string; message: string; refresh: () => void; data: unknown }
}) {
  const { pending, error, message, refresh, data } = portal
  return (
    <>
      {error && (
        <div role="alert" className="notice text-danger">
          {error}{' '}
          <button className="underline" onClick={refresh}>
            Refresh
          </button>
        </div>
      )}
      <div role="status" className="empty:hidden notice">
        {pending || (!error && (message || (!data && 'Loading…')))}
      </div>
    </>
  )
}
export function Refresh({ onClick }: { onClick: () => void }) {
  return (
    <button className="btn" onClick={onClick}>
      <RefreshCw size={16} /> Refresh
    </button>
  )
}
