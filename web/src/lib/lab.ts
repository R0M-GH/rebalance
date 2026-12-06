/**
 * Strategy Lab maths, pure so it runs in the browser and in tests.
 * Data comes from scripts/build_lab.py -> src/data/lab.json (monthly returns since 1999).
 */

export type LabStrategy = { id: string; name: string; blurb: string; leverage: string }
export type LabStats = {
  cagr: number
  maxdd: number
  worstYear: number
  worst5y: number | null
  beat5y: number | null
  growth: number
}
export type LabData = {
  generated: string
  through: string
  assumptions: string
  strategies: LabStrategy[]
  months: string[]
  monthly: Record<string, number[]>
  stats: Record<string, Record<string, LabStats>>
  periods: Record<string, Record<string, number>>
  periodRanges: Record<string, [string, string | null]>
}

export type Simulation = {
  values: number[]
  drawdowns: number[]
  contributed: number
  final: number
  worstDrop: number
}

/** First month index on or after January of `year`. */
export function startIndex(months: string[], year: number): number {
  const i = months.findIndex((m) => Number(m.slice(0, 4)) >= year)
  return i < 0 ? months.length - 1 : i
}

/**
 * Grow `startAmount` from month `from`, adding `monthly` at the start of every later month.
 * values[k] is the balance at the end of month from+k.
 */
export function simulate(returns: number[], from: number, startAmount: number, monthly: number): Simulation {
  const values: number[] = []
  const drawdowns: number[] = []
  let balance = startAmount
  let contributed = startAmount
  // Drawdown is measured on a $1 "unit" so deposits never hide or create a drop.
  let unit = 1
  let unitPeak = 1
  let worst = 0
  for (let i = from; i < returns.length; i++) {
    if (i > from && monthly > 0) {
      balance += monthly
      contributed += monthly
    }
    const r = returns[i] ?? 0
    balance *= 1 + r
    unit *= 1 + r
    unitPeak = Math.max(unitPeak, unit)
    const dd = unit / unitPeak - 1
    worst = Math.min(worst, dd)
    values.push(balance)
    drawdowns.push(dd)
  }
  return { values, drawdowns, contributed, final: values.at(-1) ?? startAmount, worstDrop: worst }
}

/** "Nice" log-scale gridlines (1, 2, 5 x 10^k) between lo and hi. */
export function logTicks(lo: number, hi: number): number[] {
  const out: number[] = []
  if (!(lo > 0) || !(hi > lo)) return out
  for (let e = Math.floor(Math.log10(lo)); e <= Math.ceil(Math.log10(hi)); e++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** e
      if (v >= lo && v <= hi) out.push(v)
    }
  }
  return out.length > 6 ? out.filter((v) => /^1/.test(String(v))) : out
}

export function compactMoney(n: number): string {
  if (n >= 1e6) return `$${(n / 1e6).toFixed(n >= 1e7 ? 0 : 1)}M`
  if (n >= 1e3) return `$${(n / 1e3).toFixed(n >= 1e5 ? 0 : 1)}k`
  return `$${Math.round(n)}`
}
