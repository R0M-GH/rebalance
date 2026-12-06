import { describe, expect, test } from 'vitest'
import data from '@/data/lab.json'
import { logTicks, simulate, startIndex, type LabData } from './lab'

describe('simulate', () => {
  test('lump sum compounds month by month', () => {
    const s = simulate([0.1, -0.5, 1], 0, 100, 0)
    expect(s.values.map((v) => +v.toFixed(2))).toEqual([110, 55, 110])
    expect(s.contributed).toBe(100)
  })

  test('monthly deposits arrive before each later month and are not counted as drawdown', () => {
    const s = simulate([0, 0, 0], 0, 100, 50)
    expect(s.values).toEqual([100, 150, 200])
    expect(s.contributed).toBe(200)
    expect(s.worstDrop).toBe(0)
  })

  test('drawdown is the strategy’s, peak to trough', () => {
    const s = simulate([0.5, -0.4, 0.1], 0, 100, 1000)
    expect(s.worstDrop).toBeCloseTo(-0.4)
  })

  test('starts mid-series', () => {
    expect(simulate([9, 9, 0.1], 2, 100, 0).values).toEqual([110.00000000000001])
  })
})

test('startIndex finds January of the year', () => {
  expect(startIndex(['1999-04', '1999-12', '2000-01', '2000-02'], 2000)).toBe(2)
  expect(startIndex(['1999-04'], 1999)).toBe(0)
})

test('logTicks gives 1-2-5 steps inside the range', () => {
  expect(logTicks(8000, 60000)).toEqual([10000, 20000, 50000])
})

test('lab.json is consistent', () => {
  const lab = data as unknown as LabData
  for (const s of lab.strategies) {
    expect(lab.monthly[s.id]).toHaveLength(lab.months.length)
    expect(lab.stats[s.id]?.['1999']?.cagr).toBeTypeOf('number')
  }
  // The full-period monthly compounding should match the daily stat (same returns, different grouping).
  const f = lab.monthly['f']!.reduce((g, r) => g * (1 + r), 1)
  expect(f / lab.stats['f']!['1999']!.growth).toBeCloseTo(1, 2)
})
