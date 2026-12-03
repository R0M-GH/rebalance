'use client'

import { useRouter } from 'next/navigation'
import { useEffect, useRef } from 'react'

/** The home-screen app can sit in the background for days; re-render with fresh data when it comes back. */
const MIN_AWAY_MS = 60_000

export function RefreshOnResume() {
  const router = useRouter()
  const hiddenAt = useRef<number | null>(null)
  useEffect(() => {
    const onChange = () => {
      if (document.visibilityState === 'hidden') {
        hiddenAt.current = Date.now()
      } else if (hiddenAt.current != null && Date.now() - hiddenAt.current > MIN_AWAY_MS) {
        hiddenAt.current = null
        router.refresh()
      }
    }
    document.addEventListener('visibilitychange', onChange)
    return () => document.removeEventListener('visibilitychange', onChange)
  }, [router])
  return null
}
