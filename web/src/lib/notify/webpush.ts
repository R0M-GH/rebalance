import 'server-only'
import webpush from 'web-push'
import { env } from '@/lib/env'

/**
 * Web Push to the Rebalance home-screen app (pattern from Nexus).
 * The browser subscribes in Settings; we encrypt each payload to its keys, sign with
 * VAPID, and POST to the push service. public/sw.js shows it. 404/410 = device gone.
 */

const TTL_SECONDS = 12 * 60 * 60
const ERROR_LIMIT = 200

/** The only hosts we POST to. The endpoint comes from a browser, so it is never trusted blindly. */
const PUSH_SERVICE_HOSTS = ['push.apple.com', 'fcm.googleapis.com', 'push.services.mozilla.com', 'notify.windows.com']

export type PushDevice = { id: string; endpoint: string; p256dh: string; auth: string }
/** `badge`: set the home-screen app badge (a trade to place). */
export type PushMessage = { title: string; body: string; url: string; badge?: boolean }
export type FanOutResult = { sent: string[]; gone: string[]; errors: string[] }

export function isPushServiceEndpoint(endpoint: string): boolean {
  let url: URL
  try {
    url = new URL(endpoint)
  } catch {
    return false
  }
  if (url.protocol !== 'https:') return false
  return PUSH_SERVICE_HOSTS.some((host) => url.hostname === host || url.hostname.endsWith(`.${host}`))
}

export function isPushConfigured(): boolean {
  return Boolean(env.vapidPublicKey() && env.vapidPrivateKey())
}

/** Sends to every device; never throws. */
export async function fanOut(devices: PushDevice[], send: (d: PushDevice) => Promise<void>): Promise<FanOutResult> {
  const outcomes = await Promise.allSettled(devices.map((d) => send(d)))
  return outcomes.reduce<FanOutResult>(
    (acc, outcome, i) => {
      const id = devices[i]!.id
      if (outcome.status === 'fulfilled') return { ...acc, sent: [...acc.sent, id] }
      const status = (outcome.reason as { statusCode?: number } | null)?.statusCode
      if (status === 404 || status === 410) return { ...acc, gone: [...acc.gone, id] }
      return { ...acc, errors: [...acc.errors, describe(outcome.reason)] }
    },
    { sent: [], gone: [], errors: [] }
  )
}

export async function sendToDevices(devices: PushDevice[], message: PushMessage): Promise<FanOutResult> {
  if (!isPushConfigured()) return { sent: [], gone: [], errors: ['VAPID keys are not set'] }
  const payload = JSON.stringify(message)
  const options: webpush.RequestOptions = {
    TTL: TTL_SECONDS,
    urgency: 'normal',
    vapidDetails: { subject: env.appBaseUrl(), publicKey: env.vapidPublicKey(), privateKey: env.vapidPrivateKey() },
  }
  const allowed = devices.filter((d) => isPushServiceEndpoint(d.endpoint))
  return fanOut(allowed, async (d) => {
    await webpush.sendNotification({ endpoint: d.endpoint, keys: { p256dh: d.p256dh, auth: d.auth } }, payload, options)
  })
}

function describe(error: unknown): string {
  const message = error instanceof Error ? error.message : String(error)
  const body = (error as { body?: unknown } | null)?.body
  const detail = typeof body === 'string' && body.trim() ? `: ${body.trim()}` : ''
  return `${message}${detail}`.slice(0, ERROR_LIMIT)
}
