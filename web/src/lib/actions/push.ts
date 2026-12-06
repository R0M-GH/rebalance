'use server'

import { headers } from 'next/headers'
import { z } from 'zod'
import { requireUserId } from '@/lib/auth'
import { dispatch } from '@/lib/notify/dispatch'
import { isPushServiceEndpoint } from '@/lib/notify/webpush'
import * as repo from '@/lib/repo'
import { withDb } from '@/lib/db'

/** Device registration for Web Push, called from Settings after the browser grants permission. */

export type PushResult = { ok: true; devices: number } | { ok: false; error: string }

const base64Url = z.string().min(16).max(256).regex(/^[A-Za-z0-9_-]+=*$/)
const subscriptionSchema = z.object({
  endpoint: z.string().url().max(1024),
  keys: z.object({ p256dh: base64Url, auth: base64Url }),
})
const endpointSchema = z.object({ endpoint: z.string().url().max(1024) })

async function guard(fn: () => Promise<PushResult>): Promise<PushResult> {
  try {
    return await fn()
  } catch (error) {
    if (error && typeof error === 'object' && 'digest' in error && String(error.digest).startsWith('NEXT_')) throw error
    console.error('push action failed', error)
    return { ok: false, error: 'Something went wrong. Try again.' }
  }
}

export async function subscribePush(input: unknown): Promise<PushResult> {
  return guard(async () => {
    await requireUserId()
    const parsed = subscriptionSchema.safeParse(input)
    if (!parsed.success) return { ok: false, error: 'The browser sent an invalid subscription.' }
    if (!isPushServiceEndpoint(parsed.data.endpoint)) return { ok: false, error: 'Unknown push service.' }
    const userAgent = (await headers()).get('user-agent')?.slice(0, 400) ?? null
    await withDb(() => repo.upsertDevice({ endpoint: parsed.data.endpoint, ...parsed.data.keys, userAgent }))
    return { ok: true, devices: await withDb(() => repo.countDevices()) }
  })
}

export async function unsubscribePush(input: unknown): Promise<PushResult> {
  return guard(async () => {
    await requireUserId()
    const parsed = endpointSchema.safeParse(input)
    if (!parsed.success) return { ok: false, error: 'Invalid request.' }
    await withDb(() => repo.removeDevice(parsed.data.endpoint))
    return { ok: true, devices: await withDb(() => repo.countDevices()) }
  })
}

export async function sendTestPush(): Promise<PushResult> {
  return guard(async () => {
    await requireUserId()
    const [result] = await dispatch([
      {
        key: `test:${Date.now()}`,
        kind: 'test',
        title: 'Rebalance',
        body: 'Notifications work. You will only hear from me when there is something to do.',
        url: '/settings',
      },
    ])
    if (!result || result.devices === 0) return { ok: false, error: 'No device got it. Turn push off and on here.' }
    return { ok: true, devices: result.devices }
  })
}
