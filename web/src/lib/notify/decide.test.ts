import { describe, expect, test } from 'vitest'
import type { Signal } from '@/lib/ingest/schema'
import type { Plan } from '@/lib/plan'
import { decide, staleNotice, weekBucket, type DecideInput } from './decide'

const NOW = new Date('2026-12-02T21:40:00Z')

function signal(over: Partial<Signal> = {}): Signal {
  return {
    as_of: '2026-12-02',
    risk_on: true,
    hold_ticker: 'SSO',
    spy_close: 600,
    spy_ma200: 580,
    spy_vs_ma_pct: 3.4,
    pending_days: 0,
    confirm_days: 5,
    last_flip_date: '2026-12-02',
    ma_window: 200,
    ...over,
  }
}

const aligned: Plan = { status: 'aligned', mix: { SSO: 1 }, sleeveUsd: 10_000, leveragedPct: 100 }
const toSwitch: Plan = {
  status: 'switch',
  reason: 'flip',
  mix: { SSO: 1 },
  sleeveUsd: 10_000,
  leveragedPct: 0,
  moveUsd: 10_000,
  accounts: [
    {
      account: 'Roth IRA',
      steps: [
        { action: 'sell', ticker: 'VOO', usd: 10_000, shares: 18, all: true },
        { action: 'buy', ticker: 'SSO', usd: 10_000, shares: 100, all: false },
      ],
    },
  ],
}

function input(over: Partial<DecideInput> = {}): DecideInput {
  return {
    signal: signal(),
    previous: { as_of: '2026-12-01', risk_on: false },
    plan: toSwitch,
    syncError: null,
    lastSyncOkAt: NOW,
    now: NOW,
    ...over,
  }
}

const kinds = (i: DecideInput) => decide(i).map((n) => n.kind)

describe('decide with the 2.5x mix', () => {
  const mixed = { hold_ticker: 'UPRO', mix_on: { UPRO: 0.75, VOO: 0.25 }, mix_off: { VOO: 1 } }

  test('a flip up names the whole mix', () => {
    const [n] = decide(input({ signal: signal(mixed) }))
    expect(n).toMatchObject({ kind: 'flip', title: 'Switch to 75% UPRO + 25% VOO (2.5x)' })
  })

  test('heads-up while in VOO points at the mix', () => {
    const [n] = decide(
      input({ signal: signal({ ...mixed, risk_on: false, pending_days: 3 }), previous: { as_of: '2026-12-01', risk_on: false }, plan: aligned })
    )
    expect(n!.body).toContain('75% UPRO + 25% VOO (2.5x)')
  })

  test('drift past the band nudges once a month, and is not a flip reminder', () => {
    const drift: Plan = { ...toSwitch, reason: 'drift', mix: mixed.mix_on, leveragedPct: 92 }
    const i = input({ signal: signal({ ...mixed, as_of: '2027-03-10', last_flip_date: '2026-12-02' }), previous: { as_of: '2027-03-09', risk_on: true }, plan: drift })
    const notices = decide(i)
    expect(notices).toHaveLength(1)
    expect(notices[0]).toMatchObject({ key: 'rebalance:2027-03', kind: 'rebalance' })
    expect(notices[0]!.body).toContain('drifted to 92%')
  })
})

describe('decide with three tiers', () => {
  const tiered = { hold_ticker: 'VOO', mix_on: { UPRO: 0.75, VOO: 0.25 }, mix_mid: { VOO: 1 }, mix_off: { VOO: 0.5, SGOV: 0.5 } }

  test('swings rising inside an uptrend is a switch, explained by the swings', () => {
    const s = signal({ ...tiered, risk_on: true, tier: 'turbulent', mix: { VOO: 1 }, calm: false, vol_limit: 25 })
    const [n] = decide(input({ signal: s, previous: { as_of: '2026-12-01', risk_on: true, tier: 'up' } }))
    expect(n).toMatchObject({ kind: 'flip', title: 'Switch to VOO (1x)' })
    expect(n!.body).toContain('Market swings ran above 25% a year for 5 closes')
  })

  test('the first tiered day after an untiered one is not a switch when the side is the same', () => {
    const s = signal({ ...tiered, risk_on: false, tier: 'down', mix: { VOO: 0.5, SGOV: 0.5 }, calm: false })
    expect(decide(input({ signal: s, previous: { as_of: '2026-12-01', risk_on: false }, plan: aligned }))).toEqual([])
  })

  test('a downtrend flip names the half T-bill mix', () => {
    const s = signal({ ...tiered, risk_on: false, tier: 'down', mix: { VOO: 0.5, SGOV: 0.5 } })
    const [n] = decide(input({ signal: s, previous: { as_of: '2026-12-01', risk_on: true, tier: 'up' } }))
    expect(n!.title).toBe('Switch to 50% VOO + 50% SGOV (0.5x)')
  })
})

describe('decide', () => {
  test('a flip sends one push that names the trade', () => {
    const [notice, ...rest] = decide(input())
    expect(rest).toEqual([])
    expect(notice).toMatchObject({ key: 'flip:2026-12-02', kind: 'flip', title: 'Switch to SSO (2x)' })
    expect(notice!.body).toContain('above its 200-day average 5 days')
    expect(notice!.body).toContain('Roth IRA: sell all 18 VOO')
  })

  test('a flip to VOO explains the downside move', () => {
    const [notice] = decide(
      input({ signal: signal({ risk_on: false, hold_ticker: 'VOO' }), previous: { as_of: '2026-12-01', risk_on: true } })
    )
    expect(notice!.title).toBe('Switch to VOO (1x)')
    expect(notice!.body).toContain('below its 200-day')
  })

  test('a flip with holdings already matching says so', () => {
    const [notice] = decide(input({ plan: aligned }))
    expect(notice!.body).toContain('Nothing to trade')
  })

  test('no previous day means no flip push (first ingest)', () => {
    expect(kinds(input({ previous: null, plan: aligned }))).toEqual([])
  })

  test('a re-run of the same day is not a flip', () => {
    expect(kinds(input({ previous: { as_of: '2026-12-02', risk_on: false }, plan: aligned }))).toEqual([])
  })

  test('the day after a flip, an undone switch reminds once (keyed by the flip)', () => {
    const notices = decide(
      input({ signal: signal({ as_of: '2026-12-03', last_flip_date: '2026-12-02' }), previous: { as_of: '2026-12-02', risk_on: true } })
    )
    expect(notices).toHaveLength(1)
    expect(notices[0]).toMatchObject({ key: 'reminder:2026-12-02', kind: 'reminder' })
  })

  test('no reminder when holdings already match', () => {
    const i = input({ signal: signal({ as_of: '2026-12-03' }), previous: { as_of: '2026-12-02', risk_on: true }, plan: aligned })
    expect(kinds(i)).toEqual([])
  })

  test('heads-up fires at 3 of 5, not at 2 or 4', () => {
    const at = (pending_days: number) =>
      kinds(input({ signal: signal({ pending_days, last_flip_date: '2026-11-01' }), previous: { as_of: '2026-12-01', risk_on: true }, plan: aligned }))
    expect(at(2)).toEqual([])
    expect(at(3)).toEqual(['heads_up'])
    expect(at(4)).toEqual([])
  })

  test('heads-up says which way it is heading', () => {
    const [n] = decide(
      input({ signal: signal({ pending_days: 3 }), previous: { as_of: '2026-12-01', risk_on: true }, plan: aligned })
    )
    expect(n!.body).toBe('3 of 5 closes below the 200-day. 2 more and the plan moves to VOO (1x).')
  })

  test('reauth nags weekly, not daily', () => {
    const a = decide(input({ previous: null, plan: aligned, syncError: 'reauth_required' }))
    const b = decide(input({ previous: null, plan: aligned, syncError: 'reauth_required', now: new Date(NOW.getTime() + 86_400_000) }))
    expect(a.map((n) => n.kind)).toEqual(['reauth'])
    expect(a[0]!.url).toBe('/settings')
    const sameWeek = weekBucket(NOW) === weekBucket(new Date(NOW.getTime() + 86_400_000))
    expect(a[0]!.key === b[0]!.key).toBe(sameWeek)
  })

  test('sync failures stay quiet for 48h', () => {
    const recent = new Date(NOW.getTime() - 24 * 3_600_000)
    const old = new Date(NOW.getTime() - 49 * 3_600_000)
    const base = { previous: null, plan: aligned, syncError: 'sync_failed' as const }
    expect(kinds(input({ ...base, lastSyncOkAt: recent }))).toEqual([])
    expect(kinds(input({ ...base, lastSyncOkAt: old }))).toEqual(['sync_failed'])
    expect(kinds(input({ ...base, lastSyncOkAt: null }))).toEqual(['sync_failed'])
  })

  test('not_configured never nags', () => {
    expect(kinds(input({ previous: null, plan: aligned, syncError: 'not_configured' }))).toEqual([])
  })
})

describe('staleNotice', () => {
  const hoursAgo = (h: number) => new Date(NOW.getTime() - h * 3_600_000)

  test('quiet when the job reported recently', () => {
    expect(staleNotice(hoursAgo(4), NOW, '2026-12-02', 3)).toBeNull()
  })

  test('fires on a weekday with no recent report', () => {
    expect(staleNotice(hoursAgo(30), NOW, '2026-12-02', 3)).toMatchObject({ key: 'stale:2026-12-02', kind: 'stale' })
    expect(staleNotice(null, NOW, '2026-12-02', 3)?.kind).toBe('stale')
  })

  test('quiet on weekends', () => {
    expect(staleNotice(hoursAgo(50), NOW, '2026-12-05', 6)).toBeNull()
    expect(staleNotice(hoursAgo(50), NOW, '2026-12-06', 0)).toBeNull()
  })
})
