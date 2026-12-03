'use client'

import { useEffect } from 'react'

/** Home-screen badge: a "1" while there is a trade to place, cleared once the plan is done. */
export function AppBadge({ isOn }: { isOn: boolean }) {
  useEffect(() => {
    const nav = navigator as Navigator & { setAppBadge?: (n?: number) => Promise<void>; clearAppBadge?: () => Promise<void> }
    try {
      const pending = isOn ? nav.setAppBadge?.(1) : nav.clearAppBadge?.()
      pending?.catch(() => undefined)
    } catch {
      // Badging is optional (needs iOS 16.4+ and notification permission).
    }
  }, [isOn])
  return null
}
