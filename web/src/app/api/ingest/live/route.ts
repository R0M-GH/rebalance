import { NextResponse, type NextRequest } from 'next/server'
import { livePayloadSchema, type LivePayload } from '@/lib/ingest/schema'
import { readSigned } from '@/lib/ingest/signed'
import * as repo from '@/lib/repo'

/**
 * The Lambda's intraday check (every 30 min in market hours, or "Sync now"): a live quote and
 * fresh holdings. Same HMAC front door as /api/ingest. It never changes the signal and never
 * pushes; the after-close report stays the only thing that does.
 */

export const dynamic = 'force-dynamic'

export async function POST(request: NextRequest) {
  const signed = await readSigned(request, (json) => livePayloadSchema.safeParse(json))
  if ('response' in signed) return signed.response
  const payload = signed.data as LivePayload
  await repo.saveLive(payload)
  return NextResponse.json({ ok: true, quote: payload.live != null, holdings: payload.holdings != null })
}
