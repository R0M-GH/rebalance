import type { Account } from '@/lib/ingest/schema'
import type { SleeveDay } from '@/lib/ledger'
import { marketDay, money, pct } from '@/lib/format'
import { isSleeveTicker } from '@/lib/plan'

/**
 * The Roth's S&P money: what it's worth, what you paid, and (once a few closes are in) how it has
 * grown next to Rule F done perfectly and to just holding VOO.
 */

const W = 340
const H = 96
const MIN_DAYS_FOR_CHART = 3

const SERIES = [
  { key: 'twr', label: 'You', style: { stroke: 'var(--fg)', strokeWidth: 1.8 } },
  { key: 'model', label: 'Rule F', style: { stroke: 'var(--mint)', strokeWidth: 1.3 } },
  { key: 'voo', label: 'VOO only', style: { stroke: 'var(--cool)', strokeWidth: 1.3, strokeDasharray: '3 3' } },
] as const

type Props = { days: SleeveDay[]; accounts: Account[]; prices: Record<string, number> }

function sleeveNow(accounts: Account[], prices: Record<string, number>) {
  let value = 0
  let cost = 0
  let costKnown = true
  let cash = 0
  for (const a of accounts) {
    cash += a.cash_usd ?? 0
    for (const p of a.positions.filter((q) => isSleeveTicker(q.ticker))) {
      value += p.value_usd ?? (prices[p.ticker] ?? 0) * p.shares
      if (p.cost_basis_usd == null) costKnown = false
      else cost += p.cost_basis_usd
    }
  }
  return { invested: value, cash, cost: costKnown && cost > 0 ? cost : null }
}

function GrowthChart({ days }: { days: SleeveDay[] }) {
  const values = days.flatMap((d) => [d.twr, d.model, d.voo])
  const lo = Math.min(...values)
  const hi = Math.max(...values)
  const pad = (hi - lo) * 0.08 || 0.005
  const x = (i: number) => (i / (days.length - 1)) * W
  const y = (v: number) => 6 + (1 - (v - (lo - pad)) / (hi - lo + 2 * pad)) * (H - 12)
  const base = y(1)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Growth of the Roth S&P money versus Rule F and VOO">
      <line x1={0} x2={W} y1={base} y2={base} style={{ stroke: 'var(--hairline)', strokeWidth: 1 }} />
      {SERIES.slice()
        .reverse()
        .map((s) => (
          <path
            key={s.key}
            d={days.map((d, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(d[s.key]).toFixed(1)}`).join(' ')}
            style={{ fill: 'none', strokeLinejoin: 'round', ...s.style }}
          />
        ))}
    </svg>
  )
}

export function GrowthCard({ days, accounts, prices }: Props) {
  const now = sleeveNow(accounts, prices)
  const total = now.invested + now.cash
  if (total < 1) return null
  const gain = now.cost != null ? now.invested - now.cost : null
  const last = days.at(-1)

  return (
    <section className="card p-5">
      <div className="flex items-baseline justify-between gap-3">
        <p className="label">Roth S&amp;P money</p>
        {days[0] && <p className="text-[12px] text-muted">tracking since {marketDay(days[0].as_of, { month: 'short', day: 'numeric' })}</p>}
      </div>
      <p className="mt-2 font-mono text-[32px] font-semibold leading-none tracking-tight">{money(total)}</p>
      <p className="mt-2 text-[13px] text-muted">
        {money(now.invested)} invested
        {now.cash >= 1 && (
          <>
            {' '}
            · <span className="text-act">{money(now.cash)} cash</span>
          </>
        )}
        {gain != null && now.cost != null && (
          <>
            {' '}
            ·{' '}
            <span className={gain >= 0 ? 'text-mint' : 'text-bad'}>
              {gain >= 0 ? '+' : '−'}
              {money(Math.abs(gain))} ({pct((gain / now.cost) * 100)})
            </span>{' '}
            on what you paid
          </>
        )}
      </p>

      {days.length >= MIN_DAYS_FOR_CHART && last ? (
        <>
          <div className="mt-4">
            <GrowthChart days={days} />
          </div>
          <dl className="mt-2 grid grid-cols-3 gap-2">
            {SERIES.map((s) => (
              <div key={s.key} className="rounded-xl bg-surface-2 px-3 py-2">
                <dt className="flex items-center gap-1.5 text-[11px] text-muted">
                  <svg width="14" height="4" aria-hidden>
                    <line x1="0" x2="14" y1="2" y2="2" style={{ ...s.style, strokeWidth: 2 }} />
                  </svg>
                  {s.label}
                </dt>
                <dd className="mt-0.5 font-mono text-[14px]">{pct((last[s.key] - 1) * 100)}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-[12px] leading-relaxed text-muted">
            Time-weighted, so deposits don&apos;t count as growth. Cash earns nothing here, so idle cash pulls &ldquo;You&rdquo; below
            &ldquo;Rule F&rdquo;.
          </p>
        </>
      ) : (
        <p className="mt-3 text-[12px] leading-relaxed text-muted">
          The growth chart (you vs. Rule F vs. just VOO) fills in after a few closes.
        </p>
      )}
    </section>
  )
}
