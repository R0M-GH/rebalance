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

describe('buildPlan', () => {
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
