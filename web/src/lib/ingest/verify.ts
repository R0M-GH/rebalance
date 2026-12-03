import { createHmac, timingSafeEqual } from 'node:crypto'

/**
 * Checks the Lambda's signature: hex HMAC-SHA256 over "<timestamp>.<raw body>"
 * (rebalance/v2/ingest.py::sign). Replay is blocked by the caller recording the
 * signature; this function only checks authenticity and freshness.
 */
export const MAX_SKEW_SECONDS = 300

export type VerifyResult = { ok: true } | { ok: false; reason: 'missing' | 'stale' | 'bad_signature' }

export function verifySignature(
  secret: string,
  timestampHeader: string | null,
  signatureHeader: string | null,
  rawBody: string,
  nowSeconds: number = Math.floor(Date.now() / 1000)
): VerifyResult {
  if (!timestampHeader || !signatureHeader) return { ok: false, reason: 'missing' }
  if (!/^\d{1,12}$/.test(timestampHeader) || !/^[0-9a-f]{64}$/.test(signatureHeader)) {
    return { ok: false, reason: 'bad_signature' }
  }
  const ts = Number(timestampHeader)
  if (Math.abs(nowSeconds - ts) > MAX_SKEW_SECONDS) return { ok: false, reason: 'stale' }

  const expected = createHmac('sha256', secret).update(`${ts}.${rawBody}`).digest()
  const given = Buffer.from(signatureHeader, 'hex')
  if (given.length !== expected.length || !timingSafeEqual(given, expected)) {
    return { ok: false, reason: 'bad_signature' }
  }
  return { ok: true }
}
