import 'server-only'
import { NextResponse, type NextRequest } from 'next/server'
import { env } from '@/lib/env'
import { verifySignature } from '@/lib/ingest/verify'
import * as repo from '@/lib/repo'

/**
 * Shared front door for the Lambda's reports: size cap, HMAC signature and freshness, JSON, then
 * the replay guard. Schema checks stay with each route (a close report can't pass as a live one).
 */

const MAX_BODY_BYTES = 256 * 1024

export const reject = (status: number, error: string) => NextResponse.json({ ok: false, error }, { status })

export async function readSigned(
  request: NextRequest,
  parse: (json: unknown) => { success: true; data: unknown } | { success: false; error: { issues: unknown[] } }
): Promise<{ data: unknown } | { response: NextResponse }> {
  const length = Number(request.headers.get('content-length') ?? 0)
  if (length > MAX_BODY_BYTES) return { response: reject(413, 'too large') }
  const raw = await request.text()
  if (Buffer.byteLength(raw) > MAX_BODY_BYTES) return { response: reject(413, 'too large') }

  const signature = request.headers.get('x-rebalance-signature')
  const verdict = verifySignature(env.ingestSecret(), request.headers.get('x-rebalance-timestamp'), signature, raw)
  if (!verdict.ok) return { response: reject(401, 'unauthorized') }

  let json: unknown
  try {
    json = JSON.parse(raw)
  } catch {
    return { response: reject(400, 'invalid json') }
  }
  const parsed = parse(json)
  if (!parsed.success) {
    console.error('ingest schema mismatch', parsed.error.issues.slice(0, 5))
    return { response: reject(422, 'payload does not match schema') }
  }
  if (!(await repo.claimIngest(signature!))) return { response: reject(409, 'replayed') }
  return { data: parsed.data }
}
