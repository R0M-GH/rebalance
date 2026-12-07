import type { Trend } from '@/lib/ingest/schema'

/**
 * Six months of SPY against its 200-day average, drawn on the server as plain SVG.
 * The strip underneath shows which fund the rule held (mint = leveraged mix, blue = VOO).
 * No axes or gridlines: the point is the shape and where the latest close sits.
 */

const W = 340
const PLOT_TOP = 8
const PLOT_BOTTOM = 96
const STRIP_Y = 104
const STRIP_H = 4
const LABEL_Y = 124
const H = 130

type Props = { trend: Trend; line?: number | null; sessions?: number }

function pathOf(values: number[], x: (i: number) => number, y: (v: number) => number): string {
  return values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(' ')
}

function runs(on: (0 | 1)[]): { start: number; end: number; on: 0 | 1 }[] {
  const out: { start: number; end: number; on: 0 | 1 }[] = []
  on.forEach((v, i) => {
    const last = out.at(-1)
    if (last && last.on === v) last.end = i
    else out.push({ start: i, end: i, on: v })
  })
  return out
}

function monthTicks(dates: string[]): { i: number; label: string }[] {
  const ticks: { i: number; label: string }[] = []
  dates.forEach((d, i) => {
    if (i > 0 && d.slice(5, 7) !== dates[i - 1]!.slice(5, 7)) {
      const label = new Date(`${d}T12:00:00Z`).toLocaleDateString('en-US', { month: 'short', timeZone: 'UTC' })
      ticks.push({ i, label })
    }
  })
  return ticks
}

export function TrendChart({ trend, line, sessions = 126 }: Props) {
  const from = Math.max(0, trend.dates.length - sessions)
  const dates = trend.dates.slice(from)
  const spy = trend.spy.slice(from)
  const ma = trend.ma.slice(from)
  const on = trend.on.slice(from)
  if (dates.length < 2) return null

  const all = [...spy, ...ma, ...(line ? [line] : [])]
  const lo = Math.min(...all)
  const hi = Math.max(...all)
  const pad = (hi - lo) * 0.06 || 1
  const x = (i: number) => (i / (dates.length - 1)) * W
  const y = (v: number) => PLOT_TOP + (1 - (v - (lo - pad)) / (hi - lo + 2 * pad)) * (PLOT_BOTTOM - PLOT_TOP)
  const lastOn = on.at(-1) === 1
  const regime = lastOn ? 'var(--mint)' : 'var(--cool)'
  const endX = x(dates.length - 1)
  const endY = y(spy.at(-1)!)
  const last = spy.at(-1)!
  const lastMa = ma.at(-1)!
  const label = `SPY ${last.toFixed(2)}, ${last >= lastMa ? 'above' : 'below'} its 200-day average of ${lastMa.toFixed(2)}. The rule ${lastOn ? 'holds the leveraged mix' : 'holds VOO'}.`

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label={label}>
      {runs(on).map((r) => (
        <rect
          key={r.start}
          x={x(r.start)}
          y={STRIP_Y}
          width={Math.max(x(r.end) - x(r.start), 1.5)}
          height={STRIP_H}
          rx={2}
          style={{ fill: r.on ? 'var(--mint)' : 'var(--cool)', opacity: 0.75 }}
        />
      ))}
      {line != null && (
        <line
          x1={W - 64}
          x2={W}
          y1={y(line)}
          y2={y(line)}
          style={{ stroke: 'var(--act)', strokeWidth: 1.25, strokeDasharray: '2 3' }}
        />
      )}
      <path d={pathOf(ma, x, y)} style={{ fill: 'none', stroke: 'var(--muted)', strokeWidth: 1.25, strokeDasharray: '3 3' }} />
      <path d={pathOf(spy, x, y)} style={{ fill: 'none', stroke: 'var(--fg)', strokeWidth: 1.6, strokeLinejoin: 'round' }} />
      <circle cx={endX - 4} cy={endY} r={8} style={{ fill: regime, opacity: 0.2 }} />
      <circle cx={endX - 4} cy={endY} r={3.5} style={{ fill: regime }} />
      {monthTicks(dates)
        .filter((t) => x(t.i) < W - 18) // a label this close to the edge would be clipped
        .map((t) => (
        <text key={t.i} x={x(t.i)} y={LABEL_Y} className="font-mono" style={{ fill: 'var(--muted)', fontSize: 9 }}>
          {t.label}
        </text>
      ))}
    </svg>
  )
}
