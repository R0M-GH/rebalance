import { describe, expect, test } from 'vitest'
import type { Account } from './ingest/schema'
import { buildPlan, describeSteps } from './plan'

const prices = { SSO: 64, VOO: 680, SPY: 739 }
const roth = (positions: Account['positions'], kind: Account['kind'] = 'roth'): Account => ({
  name: 'Roth IRA',
  kind,
  cash_usd: 1040,
  positions,
})
const pos = (ticker: string, sh: number, value: number | null = null) => ({
  ticker,
  shares: sh,
  value_usd: value,
  cost_basis_usd: null,
})

describe('buildPlan', () => {
  test('risk-off with SSO held: sell all SSO, buy VOO with the proceeds', () => {
    const plan = buildPlan({ risk_on: false }, [roth([pos('SSO', 100), pos('SMH', 10)])], prices, ['roth'])
    expect(plan.status).toBe('switch')
    if (plan.status !== 'switch') return
    expect(plan.moveUsd).toBe(6400)
    expect(plan.accounts[0]!.steps).toEqual([
      { action: 'sell', ticker: 'SSO', usd: 6400, shares: 100, all: true },
      { action: 'buy', ticker: 'VOO', usd: 6400, shares: 6400 / 680, all: false },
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
    expect(plan).toMatchObject({ status: 'aligned', target: 'SSO', leveragedPct: 100 })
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
    expect(buildPlan({ risk_on: false }, null, prices, ['roth'])).toEqual({ status: 'unknown', target: 'VOO' })
  })
})
