'use client'

import { useMemo, useState } from 'react'
import { compactMoney, simulate, startIndex, type LabData } from '@/lib/lab'
import { GrowthLines, PainLines, type Line } from './lab-charts'

/** Pick strategies, a start year and how much you put in; see what would have happened. */

const COLORS: Record<string, string> = {
  spy: '#9aa59f',
  f: '#93f7cf',
  f25: '#6fd6e8',
  f3: '#c4a7ff',
  f3c: '#ffb4d0',
  n2: '#e8d58a',
  n3: '#ff9f7a',
  upro: '#f28b82',
}
const MAX_PICKS = 4
const QUICK_YEARS = [
  { year: 1999, label: '1999', hint: 'before the dot-com crash' },
  { year: 2007, label: '2007', hint: 'right before 2008' },
  { year: 2010, label: '2010', hint: 'the long bull run' },
  { year: 2020, label: '2020', hint: 'COVID onward' },
]

const pct = (n: number | null | undefined, digits = 1) =>
  n == null ? '–' : `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n * 100).toFixed(digits)}%`
const money = (n: number) => n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: 0 })

function parseAmount(s: string, max: number): number {
  const n = Number(s.replace(/[^0-9.]/g, ''))
  return Number.isFinite(n) ? Math.min(Math.max(n, 0), max) : 0
}

export function LabExplorer({ data }: { data: LabData }) {
  const firstYear = Number(data.months[0]!.slice(0, 4))
  const lastYear = Number(data.through.slice(0, 4)) - 2
  const [picked, setPicked] = useState<string[]>(['spy', 'tier', 'f25'])
  const [year, setYear] = useState(firstYear)
  const [startText, setStartText] = useState('10000')
  const [monthlyText, setMonthlyText] = useState('0')
  const [focus, setFocus] = useState('f3')

  const startAmount = parseAmount(startText, 10_000_000)
  const monthly = parseAmount(monthlyText, 1_000_000)
  const from = startIndex(data.months, year)
  const months = data.months.slice(from)
  const statYear = String(Math.max(year, firstYear))

  const sims = useMemo(
    () => picked.map((id) => ({ id, sim: simulate(data.monthly[id] ?? [], from, startAmount, monthly) })),
    [picked, data, from, startAmount, monthly]
  )
  const contributedLine = useMemo(() => months.map((_, k) => startAmount + monthly * k), [months, startAmount, monthly])
  const byId = (id: string) => data.strategies.find((s) => s.id === id)!
  const ranked = [...sims].sort((a, b) => b.sim.final - a.sim.final)
  const toggle = (id: string) => {
    setFocus(id)
    setPicked((p) => (p.includes(id) ? (p.length > 1 ? p.filter((x) => x !== id) : p) : p.length >= MAX_PICKS ? [...p.slice(1), id] : [...p, id]))
  }
  const growthLines: Line[] = sims.map(({ id, sim }) => ({ id, color: COLORS[id]!, values: sim.values }))
  const painLines: Line[] = sims.map(({ id, sim }) => ({ id, color: COLORS[id]!, values: sim.drawdowns }))
  const focused = byId(focus)

  return (
    <>
      <section className="card p-5">
        <div className="flex items-baseline justify-between">
          <p className="label">Start in</p>
          <p className="font-mono text-[28px] font-semibold leading-none">{year}</p>
        </div>
        <input
          type="range"
          min={firstYear}
          max={lastYear}
          value={year}
          onChange={(e) => setYear(Number(e.target.value))}
          aria-label="Start year"
          className="mt-3 h-11 w-full accent-[var(--mint)]"
        />
        <div className="mt-1 flex flex-wrap gap-2">
          {QUICK_YEARS.map((q) => (
            <button
              key={q.year}
              type="button"
              onClick={() => setYear(q.year)}
              title={q.hint}
              className={`h-9 rounded-full border px-3 font-mono text-[12px] ${year === q.year ? 'border-mint/50 bg-mint/10 text-mint' : 'border-hairline text-muted'}`}
            >
              {q.label}
            </button>
          ))}
        </div>
        <div className="mt-4 grid grid-cols-2 gap-3">
          <label className="block">
            <span className="text-[12px] text-muted">Start with</span>
            <input
              inputMode="numeric"
              value={startText}
              onChange={(e) => setStartText(e.target.value)}
              className="mt-1 h-11 w-full rounded-xl border border-hairline bg-surface-2 px-3 font-mono text-[15px] outline-none focus:border-mint/50"
            />
          </label>
          <label className="block">
            <span className="text-[12px] text-muted">Add each month</span>
            <input
              inputMode="numeric"
              value={monthlyText}
              onChange={(e) => setMonthlyText(e.target.value)}
              className="mt-1 h-11 w-full rounded-xl border border-hairline bg-surface-2 px-3 font-mono text-[15px] outline-none focus:border-mint/50"
            />
          </label>
        </div>
      </section>

      <section className="card p-5">
        <p className="label">Strategies · pick up to {MAX_PICKS}</p>
        <div className="mt-3 flex flex-wrap gap-2">
          {data.strategies.map((s) => {
            const on = picked.includes(s.id)
            return (
              <button
                key={s.id}
                type="button"
                onClick={() => toggle(s.id)}
                aria-pressed={on}
                className={`flex h-9 items-center gap-2 rounded-full border px-3 text-[13px] transition-colors ${on ? 'border-transparent bg-surface-2 text-fg' : 'border-hairline text-muted'}`}
              >
                <span className="size-2.5 rounded-full" style={{ background: on ? COLORS[s.id] : 'var(--hairline)' }} />
                {s.name}
              </button>
            )
          })}
        </div>
        <p className="mt-3 text-[13px] leading-relaxed text-muted">
          <span className="font-semibold" style={{ color: COLORS[focused.id] }}>
            {focused.name}
          </span>{' '}
          <span className="font-mono text-[11px]">({focused.leverage})</span>: {focused.blurb}
        </p>
      </section>

      <section className="card p-5">
        <div className="flex items-baseline justify-between">
          <p className="label">What it became</p>
          <p className="text-[12px] text-muted">log scale · ┄ what you put in</p>
        </div>
        <div className="mt-3">
          <GrowthLines lines={growthLines} months={months} contributed={monthly > 0 ? contributedLine : undefined} />
        </div>
        <ul className="mt-3 space-y-2">
          {ranked.map(({ id, sim }) => (
            <li key={id} className="flex items-center gap-3 rounded-2xl bg-surface-2 px-4 py-3">
              <span className="size-2.5 shrink-0 rounded-full" style={{ background: COLORS[id] }} />
              <span className="flex-1 text-[14px] font-medium">{byId(id).name}</span>
              <span className="text-right">
                <span className="block font-mono text-[16px] font-semibold">{money(sim.final)}</span>
                <span className="block font-mono text-[11px] text-muted">
                  {sim.contributed > 0 ? `${(sim.final / sim.contributed).toFixed(1)}× your ${compactMoney(sim.contributed)}` : ''}
                </span>
              </span>
            </li>
          ))}
        </ul>
        <p className="mt-4 label">The pain: drop from the last high</p>
        <div className="mt-2">
          <PainLines lines={painLines} months={months} />
        </div>
      </section>

      <section className="card p-5">
        <p className="label">Lump sum from {statYear === String(firstYear) ? `Mar ${firstYear}` : statYear}</p>
        <div className="mt-3 overflow-hidden rounded-xl border border-hairline">
          <table className="w-full text-left font-mono text-[12px]">
            <thead className="bg-surface-2 text-[10px] uppercase tracking-wider text-muted">
              <tr>
                <th className="px-2 py-2 font-medium" />
                <th className="px-2 py-2 font-medium">/yr</th>
                <th className="px-2 py-2 font-medium">Worst drop</th>
                <th className="px-2 py-2 font-medium">Worst 5y</th>
                <th className="px-2 py-2 font-medium">Beat S&amp;P</th>
              </tr>
            </thead>
            <tbody>
              {picked.map((id) => {
                const st = data.stats[id]?.[statYear]
                return (
                  <tr key={id} className="border-t border-hairline">
                    <td className="px-2 py-2">
                      <span className="inline-block size-2 rounded-full" style={{ background: COLORS[id] }} />
                    </td>
                    <td className="px-2 py-2 text-fg">{pct(st?.cagr)}</td>
                    <td className="px-2 py-2 text-bad">{pct(st?.maxdd, 0)}</td>
                    <td className="px-2 py-2">{st?.worst5y == null ? '–' : `${pct(st.worst5y)}/yr`}</td>
                    <td className="px-2 py-2">{st?.beat5y == null || id === 'spy' ? '–' : `${Math.round(st.beat5y * 100)}%`}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        <p className="mt-2 text-[11px] leading-relaxed text-muted">Beat S&amp;P = share of 5-year stretches that ended ahead of just holding the S&amp;P.</p>
      </section>

      <section className="card p-5">
        <p className="label">Crash test</p>
        <div className="mt-3 space-y-4">
          {Object.keys(data.periodRanges).map((label) => {
            const vals = picked.map((id) => ({ id, v: data.periods[id]?.[label] ?? 0 }))
            const scale = Math.max(0.5, ...vals.map((x) => Math.abs(x.v)))
            return (
              <div key={label}>
                <p className="text-[13px] font-medium">{label}</p>
                <div className="mt-1.5 space-y-1">
                  {vals.map(({ id, v }) => (
                    <div key={id} className="flex items-center gap-2">
                      <div className="relative h-2.5 flex-1 rounded-full bg-surface-2">
                        <div
                          className="absolute top-0 h-2.5 rounded-full"
                          style={{
                            background: COLORS[id],
                            width: `${(Math.abs(v) / scale) * 50}%`,
                            left: v >= 0 ? '50%' : `${50 - (Math.abs(v) / scale) * 50}%`,
                            opacity: v >= 0 ? 0.9 : 0.6,
                          }}
                        />
                        <div className="absolute left-1/2 top-[-2px] h-[14px] w-px bg-hairline" />
                      </div>
                      <span className={`w-16 text-right font-mono text-[12px] ${v >= 0 ? 'text-fg' : 'text-bad'}`}>{pct(v, 0)}</span>
                    </div>
                  ))}
                </div>
              </div>
            )
          })}
        </div>
      </section>

      <p className="px-1 text-[12px] leading-relaxed text-muted">
        A backtest shows what would have happened, not what will. {data.assumptions} Data through {data.through}. Rules tried on the same
        history can look better than they are, so trust the ones that hold up across every crash, not the single best number.
      </p>
    </>
  )
}
