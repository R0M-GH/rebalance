'use client'

import { RefreshCw } from 'lucide-react'
import { useRouter } from 'next/navigation'
import { useState, useTransition } from 'react'
import { syncNow } from '@/lib/actions/sync'

/**
 * How fresh the holdings are, and a button to sync with Robinhood now. The sync runs the AWS job
 * (about 30 s); the page re-renders with whatever it stored.
 */
export function SyncBar({ syncedLabel, isConfigured }: { syncedLabel: string; isConfigured: boolean }) {
  const router = useRouter()
  const [isPending, startTransition] = useTransition()
  const [error, setError] = useState<string | null>(null)

  const handleSync = () => {
    setError(null)
    startTransition(async () => {
      const result = await syncNow()
      if (!result.ok) setError(result.error)
      router.refresh()
    })
  }

  const status = isPending ? 'Syncing with Robinhood… about 30 seconds' : (error ?? `Holdings synced ${syncedLabel}`)
  return (
    <div className="flex items-center justify-between gap-3 px-1">
      <p aria-live="polite" className={`text-[13px] ${error && !isPending ? 'text-act' : 'text-muted'}`}>
        {status}
      </p>
      {isConfigured && (
        <button
          type="button"
          onClick={handleSync}
          disabled={isPending}
          className="flex min-h-11 shrink-0 items-center gap-1.5 rounded-full border border-hairline px-3.5 text-[13px] font-medium text-fg transition-colors hover:border-muted active:scale-95 disabled:opacity-60"
        >
          <RefreshCw aria-hidden className={`size-3.5 ${isPending ? 'animate-spin' : ''}`} />
          {isPending ? 'Syncing' : 'Sync now'}
        </button>
      )}
    </div>
  )
}
