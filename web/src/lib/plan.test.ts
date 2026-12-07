import { describe, expect, test } from 'vitest'
import type { Account } from './ingest/schema'
import { buildPlan, describeSteps } from './plan'

const prices = { SSO: 64, VOO: 680, SPY: 739 }
const roth = (positions: Account['positions'], kind: Account['kind'] = 'roth', cash = 0, name = 'Roth IRA'): Account => ({
  name,
  kind,
  cash_usd: cash,
  positions,
})
const pos = (ticker: string, sh: number, value: number | null = null) => ({
  ticker,
  shares: sh,
  value_usd: value,
  cost_basis_usd: null,
})

describe('buildPlan (signals stored before mixes: SSO / VOO)', () => {
  test('risk-off with SSO held: sell all SSO, buy VOO with the proceeds', () => {
    const plan = buildPlan({ risk_on: false }, [roth([pos('SSO', 100), pos('SMH', 10)])], prices, ['roth'])
    expect(plan.status).toBe('switch')
    if (plan.status !== 'switch') return
    expect(plan.moveUsd).toBe(6400)
    expect(plan.accounts[0]!.steps).toEqual([
      { action: 'sell', ticker: 'SSO', usd: 6400, shares: 100, all: true },
      { action: 'buy', ticker: 'VOO', usd: 6400, shares: 6400 / 680, all: false, cashUsd: 0 },
    ])
    expect(describeSteps(plan.accounts)[0]).toBe('Roth IRA: sell all 100 SSO (~$6,400), then buy ~$6,400 VOO')
  })

  test('risk-on with SPY held counts SPY as the off side', () => {
    const plan = buildPlan({ risk_on: true }, [roth([pos('SPY', 10, 7390)])], prices, ['roth'])
    expect(plan.status).toBe('switch')
    if (plan.status === 'switch') expect(plan.accounts[0]!.steps.at(-1)!.ticker).toBe('SSO')
  })

  test('already on the right side is aligned', () => {
    const plan = buildPlan({ risk_on: true }, [roth([pos('SSO', 100)])], prices, ['roth'])
    expect(plan).toMatchObject({ status: 'aligned', mix: { SSO: 1 }, leveragedPct: 100 })
  })

  test('dust on the wrong side does not trigger a switch', () => {
    const plan = buildPlan({ risk_on: true }, [roth([pos('SSO', 100), pos('VOO', 0.01)])], prices, ['roth'])
    expect(plan.status).toBe('aligned')
  })

  test('never touches accounts outside the sleeve kinds (taxable stays put)', () => {
    const plan = buildPlan({ risk_on: false }, [roth([pos('SSO', 100)], 'individual')], prices, ['roth'])
    expect(plan.status).toBe('unknown')
  })

  test('no holdings synced yet gives an unknown plan with the target', () => {
    expect(buildPlan({ risk_on: false }, null, prices, ['roth'])).toEqual({ status: 'unknown', mix: { VOO: 1 } })
  })

  test('idle cash in the Roth joins the buy on a switch', () => {
    const plan = buildPlan({ risk_on: false }, [roth([pos('SSO', 100)], 'roth', 1000)], prices, ['roth'])
    expect(plan.status).toBe('switch')
    if (plan.status !== 'switch') return
    expect(plan.moveUsd).toBe(6400)
    expect(plan.accounts[0]!.steps.at(-1)).toMatchObject({ action: 'buy', ticker: 'VOO', usd: 7400, cashUsd: 1000 })
    expect(describeSteps(plan.accounts)[0]).toBe(
      'Roth IRA: sell all 100 SSO (~$6,400), then buy ~$7,400 VOO (incl. $1,000 cash)'
    )
  })

  test('right side but idle cash: invest the cash, nothing to sell', () => {
    const plan = buildPlan({ risk_on: true }, [roth([pos('SSO', 100)], 'roth', 500)], prices, ['roth'])
    expect(plan.status).toBe('invest')
    if (plan.status !== 'invest') return
    expect(plan.cashUsd).toBe(500)
    expect(plan.accounts).toEqual([
      { account: 'Roth IRA', steps: [{ action: 'buy', ticker: 'SSO', usd: 500, shares: 500 / 64, all: false, cashUsd: 500 }] },
    ])
  })

  test('cash below the floor is left alone', () => {
    const plan = buildPlan({ risk_on: true }, [roth([pos('SSO', 100)], 'roth', 49)], prices, ['roth'])
    expect(plan.status).toBe('aligned')
  })

  test('an empty second Roth adds no steps', () => {
    const accounts = [roth([pos('SSO', 100)], 'roth', 0), roth([], 'roth', 0, 'Roth IRA 2')]
    const plan = buildPlan({ risk_on: false }, accounts, prices, ['roth'])
    expect(plan.status === 'switch' && plan.accounts.map((a) => a.account)).toEqual(['Roth IRA'])
  })

  test('cash outside the sleeve accounts is never spent', () => {
    const accounts = [roth([pos('SSO', 100)], 'roth', 0), roth([], 'individual', 5000, 'Individual')]
    expect(buildPlan({ risk_on: true }, accounts, prices, ['roth']).status).toBe('aligned')
  })
})

describe('buildPlan with the 2.5x mix (75% UPRO + 25% VOO / all VOO)', () => {
  const px = { SSO: 64, UPRO: 100, VOO: 500, SPY: 540 }
  const on = { risk_on: true, mix_on: { UPRO: 0.75, VOO: 0.25 }, mix_off: { VOO: 1 } }
  const off = { ...on, risk_on: false }

  test('flip up from all VOO: sell 75% of the VOO, buy UPRO with it', () => {
    const plan = buildPlan(on, [roth([pos('VOO', 20)])], px, ['roth'])
    expect(plan).toMatchObject({ status: 'switch', reason: 'flip', moveUsd: 7500 })
    if (plan.status !== 'switch') return
    expect(plan.accounts[0]!.steps).toEqual([
      { action: 'sell', ticker: 'VOO', usd: 7500, shares: 15, all: false },
      { action: 'buy', ticker: 'UPRO', usd: 7500, shares: 75, all: false, cashUsd: 0 },
    ])
    expect(describeSteps(plan.accounts)[0]).toBe('Roth IRA: sell ~15 VOO (~$7,500), then buy ~$7,500 UPRO')
  })

  test('flip down: sell all UPRO, buy VOO, keep the VOO already held', () => {
    const plan = buildPlan(off, [roth([pos('UPRO', 80), pos('VOO', 5)])], px, ['roth'])
    expect(plan).toMatchObject({ status: 'switch', reason: 'flip', moveUsd: 8000 })
    if (plan.status !== 'switch') return
    expect(plan.accounts[0]!.steps).toEqual([
      { action: 'sell', ticker: 'UPRO', usd: 8000, shares: 80, all: true },
      { action: 'buy', ticker: 'VOO', usd: 8000, shares: 16, all: false, cashUsd: 0 },
    ])
  })

  test('leftover SSO from the old rule is swapped into the mix on a flip up', () => {
    const plan = buildPlan(on, [roth([pos('SSO', 100)], 'roth', 1600)], px, ['roth'])
    expect(plan).toMatchObject({ status: 'switch', reason: 'flip' })
    if (plan.status !== 'switch') return
    const [sell, ...buys] = plan.accounts[0]!.steps
    expect(sell).toMatchObject({ action: 'sell', ticker: 'SSO', usd: 6400, all: true })
    expect(buys.map((b) => [b.ticker, b.usd, b.cashUsd])).toEqual([
      ['UPRO', 6000, 1200],
      ['VOO', 2000, 400],
    ])
  })

  test('a drifted mix inside the band is left alone', () => {
    // 87% UPRO after a rally: within 15 points of 75%.
    const plan = buildPlan(on, [roth([pos('UPRO', 87), pos('VOO', 2.6)])], px, ['roth'])
    expect(plan).toMatchObject({ status: 'aligned', leveragedPct: 87 })
  })

  test('drift past the band asks for a rebalance, not a flip', () => {
    const plan = buildPlan(on, [roth([pos('UPRO', 95), pos('VOO', 1)])], px, ['roth'])
    expect(plan).toMatchObject({ status: 'switch', reason: 'drift' })
    if (plan.status !== 'switch') return
    expect(plan.accounts[0]!.steps.map((s) => [s.action, s.ticker, Math.round(s.usd)])).toEqual([
      ['sell', 'UPRO', 2000],
      ['buy', 'VOO', 2000],
    ])
  })

  test('idle cash on the right side is split 75/25', () => {
    const plan = buildPlan(on, [roth([pos('UPRO', 75), pos('VOO', 5)], 'roth', 400)], px, ['roth'])
    expect(plan).toMatchObject({ status: 'invest', cashUsd: 400 })
    if (plan.status !== 'invest') return
    expect(plan.accounts[0]!.steps.map((s) => [s.ticker, s.usd, s.cashUsd])).toEqual([
      ['UPRO', 300, 300],
      ['VOO', 100, 100],
    ])
  })

  test('other 1x S&P funds count as VOO, so SPY is not sold for VOO', () => {
    const plan = buildPlan(off, [roth([pos('SPY', 10, 5400), pos('VOO', 2)])], px, ['roth'])
    expect(plan.status).toBe('aligned')
  })

  test('small account: a slightly-under VOO leg is not a phantom switch', () => {
    // $100 Roth at 75.5 / 24.5: VOO is under $25 but only $0.50 below target.
    const plan = buildPlan(on, [roth([pos('UPRO', 0.755), pos('VOO', 0.049)])], px, ['roth'])
    expect(plan.status).toBe('aligned')
  })

  test('small account flip up keeps the VOO share instead of selling it all', () => {
    const plan = buildPlan(on, [roth([pos('VOO', 0.2)])], px, ['roth'])
    expect(plan).toMatchObject({ status: 'switch', reason: 'flip', moveUsd: 75 })
    if (plan.status !== 'switch') return
    expect(plan.accounts[0]!.steps[0]).toMatchObject({ action: 'sell', ticker: 'VOO', usd: 75, all: false })
  })

  test('doing exactly what the plan said leaves the account aligned', () => {
    const first = buildPlan(on, [roth([pos('SSO', 100), pos('VOO', 3)], 'roth', 900)], px, ['roth'])
    if (first.status !== 'switch') throw new Error('expected a switch')
    const after: Record<string, number> = { SSO: 100, VOO: 3 }
    for (const s of first.accounts[0]!.steps) after[s.ticker] = (after[s.ticker] ?? 0) + (s.action === 'buy' ? 1 : -1) * s.shares!
    const positions = Object.entries(after).filter(([, n]) => n > 1e-9).map(([t, n]) => pos(t, n))
    expect(buildPlan(on, [roth(positions)], px, ['roth']).status).toBe('aligned')
  })

  test('a holding with no price makes the plan unknown rather than wrong', () => {
    const plan = buildPlan(on, [roth([pos('UPRO', 5), pos('VOO', 5)])], { VOO: 500 }, ['roth'])
    expect(plan.status).toBe('unknown')
  })
})

describe('buildPlan with three tiers', () => {
  const px = { SSO: 64, UPRO: 100, VOO: 500, SGOV: 100, SPY: 540 }
  const base = { mix_on: { UPRO: 0.75, VOO: 0.25 }, mix_mid: { VOO: 1 }, mix_off: { VOO: 0.5, SGOV: 0.5 } }
  const down = { ...base, risk_on: false, tier: 'down' as const, mix: { VOO: 0.5, SGOV: 0.5 } }
  const turbulent = { ...base, risk_on: true, tier: 'turbulent' as const, mix: { VOO: 1 } }

  test("today's case: old SSO + idle cash in a downtrend go half VOO, half SGOV", () => {
    const plan = buildPlan(down, [roth([pos('SSO', 100)], 'roth', 1600)], px, ['roth'])
    expect(plan).toMatchObject({ status: 'switch', reason: 'flip', moveUsd: 6400 })
    if (plan.status !== 'switch') return
    const [sell, ...buys] = plan.accounts[0]!.steps
    expect(sell).toMatchObject({ action: 'sell', ticker: 'SSO', all: true })
    expect(buys.map((b) => [b.ticker, b.usd])).toEqual([
      ['VOO', 4000],
      ['SGOV', 4000],
    ])
  })

  test('up to turbulent: sell the UPRO, keep the VOO', () => {
    const plan = buildPlan(turbulent, [roth([pos('UPRO', 75), pos('VOO', 5)])], px, ['roth'])
    expect(plan).toMatchObject({ status: 'switch', reason: 'flip', moveUsd: 7500 })
    if (plan.status !== 'switch') return
    expect(plan.accounts[0]!.steps.map((s) => [s.action, s.ticker, s.usd, s.all])).toEqual([
      ['sell', 'UPRO', 7500, true],
      ['buy', 'VOO', 7500, false],
    ])
  })

  test('other T-bill funds count as SGOV', () => {
    const plan = buildPlan(down, [roth([pos('VOO', 10), pos('BIL', 50, 5000)])], px, ['roth'])
    expect(plan.status).toBe('aligned')
  })
})
