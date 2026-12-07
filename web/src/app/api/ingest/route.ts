import { NextResponse, type NextRequest } from 'next/server'
import { env } from '@/lib/env'
import { payloadSchema, type Payload } from '@/lib/ingest/schema'
import { readSigned } from '@/lib/ingest/signed'
import { decide, type SyncError } from '@/lib/notify/decide'
import { dispatch } from '@/lib/notify/dispatch'
import { buildPlan } from '@/lib/plan'
import * as repo from '@/lib/repo'

/**
 * The AWS Lambda's daily report. Authenticated by HMAC (not the session cookie): signature
 * and freshness first, then schema, then replay. Nothing here can trade or reach Robinhood.
 */

export const dynamic = 'force-dynamic'

export async function POST(request: NextRequest) {
  const signed = await readSigned(request, (json) => payloadSchema.safeParse(json))
  if ('response' in signed) return signed.response
  const payload = signed.data as Payload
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
