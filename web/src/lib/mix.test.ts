import { describe, expect, test } from 'vitest'
import { currentMix, leverageText, mixAfterTrendFlip, mixLabel, tierOf } from './mix'

const tiered = {
  mix_on: { UPRO: 0.75, VOO: 0.25 },
  mix_mid: { VOO: 1 },
  mix_off: { VOO: 0.5, SGOV: 0.5 },
}

describe('tiers', () => {
  test('each tier has its leverage: 2.5x / 1x / 0.5x', () => {
    expect(leverageText(tiered.mix_on)).toBe('2.5x')
    expect(leverageText(tiered.mix_mid)).toBe('1x')
    expect(leverageText(tiered.mix_off)).toBe('0.5x')
    expect(mixLabel(tiered.mix_off)).toBe('50% VOO + 50% SGOV')
  })

  test('the current mix is the one the Lambda sent', () => {
    const s = { ...tiered, risk_on: true, tier: 'turbulent' as const, mix: { VOO: 1 }, calm: false }
    expect(currentMix(s)).toEqual({ VOO: 1 })
    expect(tierOf(s)).toBe('turbulent')
  })

  test('a trend flip up while swings are high goes to VOO, not leverage', () => {
    expect(mixAfterTrendFlip({ ...tiered, risk_on: false, calm: false })).toEqual({ VOO: 1 })
    expect(mixAfterTrendFlip({ ...tiered, risk_on: false, calm: true })).toEqual(tiered.mix_on)
    expect(mixAfterTrendFlip({ ...tiered, risk_on: true, calm: true })).toEqual(tiered.mix_off)
  })

  test('rows from before tiers follow risk_on, and before mixes SSO / VOO', () => {
    expect(tierOf({ risk_on: true })).toBe('up')
    expect(currentMix({ risk_on: true, mix_on: { UPRO: 0.75, VOO: 0.25 }, mix_off: { VOO: 1 } })).toEqual({ UPRO: 0.75, VOO: 0.25 })
    expect(currentMix({ risk_on: true })).toEqual({ SSO: 1 })
    expect(currentMix({ risk_on: false })).toEqual({ VOO: 1 })
  })
})
