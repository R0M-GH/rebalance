import { NextResponse, type NextRequest } from 'next/server'
import { env } from '@/lib/env'
import { payloadSchema } from '@/lib/ingest/schema'
import { verifySignature } from '@/lib/ingest/verify'
import { decide, type SyncError } from '@/lib/notify/decide'
import { dispatch } from '@/lib/notify/dispatch'
import { buildPlan } from '@/lib/plan'
import * as repo from '@/lib/repo'

/**
 * The AWS Lambda's daily report. Authenticated by HMAC (not the session cookie): signature
 * and freshness first, then replay, then schema. Nothing here can trade or reach Robinhood.
 */

export const dynamic = 'force-dynamic'
const MAX_BODY_BYTES = 256 * 1024

const reject = (status: number, error: string) => NextResponse.json({ ok: false, error }, { status })

export async function POST(request: NextRequest) {
  const length = Number(request.headers.get('content-length') ?? 0)
  if (length > MAX_BODY_BYTES) return reject(413, 'too large')
  const raw = await request.text()
  if (Buffer.byteLength(raw) > MAX_BODY_BYTES) return reject(413, 'too large')

  const signature = request.headers.get('x-rebalance-signature')
  const verdict = verifySignature(env.ingestSecret(), request.headers.get('x-rebalance-timestamp'), signature, raw)
  if (!verdict.ok) return reject(401, 'unauthorized')

  let json: unknown
  try {
    json = JSON.parse(raw)
  } catch {
    return reject(400, 'invalid json')
  }
  const parsed = payloadSchema.safeParse(json)
  if (!parsed.success) {
    console.error('ingest schema mismatch', parsed.error.issues.slice(0, 5))
    return reject(422, 'payload does not match schema')
  }
  if (!(await repo.claimIngest(signature!))) return reject(409, 'replayed')

  const payload = parsed.data
  const previous = await repo.signalBefore(payload.signal.as_of)
  const status = await repo.saveIngest(payload, env.sleeveAccountKinds())

  // Plan from the freshest holdings we have (this run's, or the last good sync).
  const holdings = payload.holdings ?? (await repo.latestHoldings())
  const plan = buildPlan(payload.signal, holdings?.accounts ?? null, payload.prices, env.sleeveAccountKinds())
  const notices = decide({
    signal: payload.signal,
    previous,
    plan,
    syncError: payload.sync_error as SyncError,
    lastSyncOkAt: status.last_sync_ok_at,
    now: new Date(),
  })
  const sent = await dispatch(notices)
  return NextResponse.json({ ok: true, as_of: payload.signal.as_of, plan: plan.status, sent })
}
