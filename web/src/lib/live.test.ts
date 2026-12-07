import { describe, expect, test } from 'vitest'
import { isFresh, previewSentence } from './live'

const preview = (over: Partial<{ risk_on: boolean; pending_days: number; flips: boolean }> = {}) => ({
  risk_on: false,
  pending_days: 0,
  flips: false,
  spy_vs_ma_pct: -0.5,
  ...over,
})

describe('previewSentence', () => {
  const now = { risk_on: false, pending_days: 0, confirm_days: 5 }

  test('a close above the line would start the count', () => {
    expect(previewSentence(now, preview({ pending_days: 1 }), 'UPRO + VOO', 'VOO')).toBe(
      'the count would go to 1 of 5 toward UPRO + VOO.'
    )
  })

  test('the fifth close would switch', () => {
    const s = previewSentence({ ...now, pending_days: 4 }, preview({ risk_on: true, flips: true }), 'UPRO + VOO', 'VOO')
    expect(s).toBe('the rule would switch to UPRO + VOO (close 5 of 5).')
  })

  test('a close back on the held side would reset the count', () => {
    expect(previewSentence({ ...now, pending_days: 2 }, preview(), 'UPRO + VOO', 'VOO')).toBe(
      'the count would reset; the rule stays in VOO.'
    )
  })

  test('steady stays steady', () => {
    expect(previewSentence(now, preview(), 'UPRO + VOO', 'VOO')).toBe('nothing would change; the rule stays in VOO.')
  })
})

test('quotes go stale after 90 minutes', () => {
  const now = new Date('2026-12-07T16:00:00Z')
  expect(isFresh(new Date('2026-12-07T15:00:00Z'), now)).toBe(true)
  expect(isFresh(new Date('2026-12-07T14:00:00Z'), now)).toBe(false)
})
