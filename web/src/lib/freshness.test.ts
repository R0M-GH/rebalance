import { describe, expect, test } from 'vitest'
import { addWeekdays, dueRunDate, earliestSwitch, isHoldingsBehind, isSignalStale } from './freshness'

// 2026-12-03 is a Thursday. EST = UTC-5 in December.
const utc = (s: string) => new Date(s)

describe('dueRunDate', () => {
  test('before 8 pm ET on a weekday, yesterday’s run is the one due', () => {
    expect(dueRunDate(utc('2026-12-03T23:00:00Z'))).toBe('2026-12-02') // 6 pm ET Thu
  })
  test('after 8 pm ET on a weekday, today’s run is due', () => {
    expect(dueRunDate(utc('2026-12-04T02:00:00Z'))).toBe('2026-12-03') // 9 pm ET Thu
  })
  test('over the weekend and Monday morning, Friday is due', () => {
    expect(dueRunDate(utc('2026-12-06T18:00:00Z'))).toBe('2026-12-04') // Sun
    expect(dueRunDate(utc('2026-12-07T14:00:00Z'))).toBe('2026-12-04') // Mon 9 am ET
  })
})

describe('isSignalStale', () => {
  test('Friday evening ingest is fresh all weekend', () => {
    expect(isSignalStale(utc('2026-12-04T21:31:00Z'), utc('2026-12-06T18:00:00Z'))).toBe(false)
  })
  test('missing Thursday’s run is stale by Thursday night', () => {
    expect(isSignalStale(utc('2026-12-02T21:31:00Z'), utc('2026-12-04T02:00:00Z'))).toBe(true)
  })
  test('a morning manual run does not count as the after-close run', () => {
    expect(isSignalStale(utc('2026-12-03T15:00:00Z'), utc('2026-12-04T02:00:00Z'))).toBe(true)
  })
  test('never ingested is stale', () => {
    expect(isSignalStale(null)).toBe(true)
  })
})

describe('weekday math', () => {
  test('skips weekends', () => {
    expect(addWeekdays('2026-12-03', 2)).toBe('2026-12-07') // Thu + 2 = Mon
  })
  test('earliest switch: 2 closes from Wed means Fri close, trade Mon', () => {
    expect(earliestSwitch('2026-12-02', 2)).toEqual({ close: '2026-12-04', trade: '2026-12-07' })
  })
})

test('holdings lagging the signal by more than 12h are flagged', () => {
  const signal = utc('2026-12-03T21:31:00Z')
  expect(isHoldingsBehind(utc('2026-12-03T21:30:00Z'), signal)).toBe(false)
  expect(isHoldingsBehind(utc('2026-12-02T21:30:00Z'), signal)).toBe(true)
  expect(isHoldingsBehind(null, signal)).toBe(false)
})
