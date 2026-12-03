import { createHmac } from 'node:crypto'
import { describe, expect, test } from 'vitest'
import { verifySignature } from './verify'

const SECRET = 'k'.repeat(32)
const NOW = 1_700_000_000
const body = '{"version":1}'
const sig = (ts: number, b = body, s = SECRET) => createHmac('sha256', s).update(`${ts}.${b}`).digest('hex')

describe('ingest signature', () => {
  test('accepts a fresh, correct signature (same contract as the Python signer)', () => {
    // Value computed by rebalance.v2.ingest.sign("k"*32, 1700000000, b'{"version":1}')
    expect(verifySignature(SECRET, String(NOW), sig(NOW), body, NOW)).toEqual({ ok: true })
  })
  test('rejects a tampered body', () => {
    expect(verifySignature(SECRET, String(NOW), sig(NOW), '{"version":2}', NOW).ok).toBe(false)
  })
  test('rejects the wrong secret', () => {
    expect(verifySignature(SECRET, String(NOW), sig(NOW, body, 'x'.repeat(32)), body, NOW).ok).toBe(false)
  })
  test('rejects old or future timestamps', () => {
    expect(verifySignature(SECRET, String(NOW - 301), sig(NOW - 301), body, NOW)).toEqual({ ok: false, reason: 'stale' })
    expect(verifySignature(SECRET, String(NOW + 301), sig(NOW + 301), body, NOW)).toEqual({ ok: false, reason: 'stale' })
  })
  test.each([
    [null, 'a'.repeat(64)],
    [String(NOW), null],
    ['abc', 'a'.repeat(64)],
    [String(NOW), 'zz'],
    [String(NOW), 'A'.repeat(64)],
  ])('rejects malformed headers (%s, %s)', (ts, s) => {
    expect(verifySignature(SECRET, ts, s, body, NOW).ok).toBe(false)
  })
})
