'use client'

import { useEffect, useState, useTransition } from 'react'
import { sendTestPush, subscribePush, unsubscribePush } from '@/lib/actions/push'

/**
 * Web Push for this device (Nexus pattern). On iPhone push exists only in the Home Screen
 * app (iOS 16.4+), and the permission prompt must be requested straight from the tap.
 */

const SW_PATH = '/sw.js'
type State = 'loading' | 'no-server-key' | 'unsupported' | 'needs-install' | 'denied' | 'off' | 'on'
type Notice = { tone: 'ok' | 'error'; text: string } | null

function base64UrlToBytes(value: string): Uint8Array<ArrayBuffer> {
  const padded = value + '='.repeat((4 - (value.length % 4)) % 4)
  const raw = atob(padded.replace(/-/g, '+').replace(/_/g, '/'))
  return Uint8Array.from(raw, (c) => c.charCodeAt(0))
}

const isIos = () => /iphone|ipad|ipod/i.test(navigator.userAgent)
const isStandalone = () =>
  window.matchMedia('(display-mode: standalone)').matches || (navigator as { standalone?: boolean }).standalone === true
const supportsPush = () => 'serviceWorker' in navigator && 'PushManager' in window && 'Notification' in window

const EXPLAIN: Record<Exclude<State, 'loading' | 'on' | 'off'>, string> = {
  'no-server-key': 'Push is not set up on the server yet (VAPID keys missing).',
  'needs-install': 'On iPhone: Share → Add to Home Screen, open Rebalance from there, then come back here.',
  unsupported: 'This browser cannot receive push.',
  denied: 'Notifications are blocked. Allow them in Settings → Notifications → Rebalance.',
}

export function PushDevice({ vapidPublicKey, devices }: { vapidPublicKey: string; devices: number }) {
  const [state, setState] = useState<State>('loading')
  const [count, setCount] = useState(devices)
  const [notice, setNotice] = useState<Notice>(null)
  const [isPending, startTransition] = useTransition()

  useEffect(() => {
    if (!vapidPublicKey) return setState('no-server-key')
    if (!supportsPush()) return setState(isIos() && !isStandalone() ? 'needs-install' : 'unsupported')
    if (Notification.permission === 'denied') return setState('denied')
    let cancelled = false
    navigator.serviceWorker
      .register(SW_PATH, { scope: '/' })
      .then((reg) => reg.pushManager.getSubscription())
      .then(async (sub) => {
        if (cancelled) return
        setState(sub ? 'on' : 'off')
        // Re-save quietly: idempotent, and it re-registers a device whose row was pruned.
        if (sub) {
          const result = await subscribePush(sub.toJSON())
          if (result.ok && !cancelled) setCount(result.devices)
        }
      })
      .catch(() => !cancelled && setState('unsupported'))
    return () => {
      cancelled = true
    }
  }, [vapidPublicKey])

  const enable = () => {
    setNotice(null)
    const permission = Notification.requestPermission() // synchronously inside the tap, for iOS
    startTransition(async () => {
      try {
        const granted = await permission
        if (granted !== 'granted') {
          setState(granted === 'denied' ? 'denied' : 'off')
          return
        }
        const reg = await navigator.serviceWorker.register(SW_PATH, { scope: '/' })
        await navigator.serviceWorker.ready
        const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: base64UrlToBytes(vapidPublicKey) })
        const result = await subscribePush(sub.toJSON())
        if (!result.ok) {
          await sub.unsubscribe()
          setNotice({ tone: 'error', text: result.error })
          return
        }
        setCount(result.devices)
        setState('on')
        setNotice({ tone: 'ok', text: 'On. You will hear from me only when there is something to do.' })
      } catch (error) {
        setNotice({ tone: 'error', text: error instanceof Error ? error.message : 'Could not turn push on.' })
      }
    })
  }

  const disable = () => {
    setNotice(null)
    startTransition(async () => {
      const reg = await navigator.serviceWorker.getRegistration('/')
      const sub = await reg?.pushManager.getSubscription()
      if (sub) {
        const result = await unsubscribePush({ endpoint: sub.endpoint })
        if (result.ok) setCount(result.devices)
        await sub.unsubscribe()
      }
      setState('off')
    })
  }

  const test = () => {
    setNotice(null)
    startTransition(async () => {
      const result = await sendTestPush()
      setNotice(result.ok ? { tone: 'ok', text: 'Sent. It should land in a few seconds.' } : { tone: 'error', text: result.error })
    })
  }

  const line =
    state === 'on' ? 'On for this device.' : state === 'off' ? 'Off for this device.' : state === 'loading' ? 'Checking…' : EXPLAIN[state]

  return (
    <div>
      <div className="flex items-center justify-between gap-3">
        <div>
          <p className="font-semibold">Notifications</p>
          <p className="mt-0.5 text-[13px] text-muted">
            {line}
            {count > 0 && <span className="text-faint"> · {count} device{count === 1 ? '' : 's'}</span>}
          </p>
        </div>
        {state === 'off' && (
          <button type="button" onClick={enable} disabled={isPending} className="btn btn-primary shrink-0">
            Turn on
          </button>
        )}
      </div>
      {state === 'on' && (
        <div className="mt-3 flex gap-2">
          <button type="button" onClick={test} disabled={isPending} className="btn">
            Send test
          </button>
          <button type="button" onClick={disable} disabled={isPending} className="btn btn-quiet">
            Turn off here
          </button>
        </div>
      )}
      {notice && (
        <p role="status" className={`mt-2 text-[13px] ${notice.tone === 'error' ? 'text-bad' : 'text-mint'}`}>
          {notice.text}
        </p>
      )}
    </div>
  )
}
