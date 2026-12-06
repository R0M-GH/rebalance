import { compactMoney, logTicks } from '@/lib/lab'

/** Plain SVG charts for the Strategy Lab. No chart library: the CSP allows only our own scripts. */

export type Line = { id: string; color: string; values: number[] }

const W = 340

function yearTicks(months: string[]): { i: number; label: string }[] {
  const span = months.length / 12
  const every = span > 16 ? 5 : span > 7 ? 2 : 1
  return months
    .map((m, i) => ({ i, y: Number(m.slice(0, 4)), isJan: m.endsWith('-01') }))
    .filter((t) => t.isJan && t.y % every === 0)
    .map((t) => ({ i: t.i, label: `'${String(t.y).slice(2)}` }))
}

export function GrowthLines({ lines, months, contributed }: { lines: Line[]; months: string[]; contributed?: number[] }) {
  const H = 190
  const top = 8
  const bottom = 168
  const all = lines.flatMap((l) => l.values).filter((v) => v > 0)
  if (all.length === 0 || months.length < 2) return null
  const lo = Math.min(...all, ...(contributed ?? []))
  const hi = Math.max(...all)
  const [a, b] = [Math.log10(lo * 0.9), Math.log10(hi * 1.1)]
  const x = (i: number) => (i / (months.length - 1)) * W
  const y = (v: number) => top + (1 - (Math.log10(Math.max(v, lo * 0.9)) - a) / (b - a)) * (bottom - top)
  const path = (vals: number[]) => vals.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(' ')

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Growth of each strategy, log scale">
      {logTicks(lo, hi).map((t) => (
        <g key={t}>
          <line x1={0} x2={W} y1={y(t)} y2={y(t)} style={{ stroke: 'var(--hairline)', strokeWidth: 1 }} />
          <text x={2} y={y(t) - 3} className="font-mono" style={{ fill: 'var(--muted)', fontSize: 9 }}>
            {compactMoney(t)}
          </text>
        </g>
      ))}
      {contributed && (
        <path d={path(contributed)} style={{ fill: 'none', stroke: 'var(--faint)', strokeWidth: 1.2, strokeDasharray: '2 3' }} />
      )}
      {lines.map((l) => (
        <path key={l.id} d={path(l.values)} style={{ fill: 'none', stroke: l.color, strokeWidth: 1.6, strokeLinejoin: 'round' }} />
      ))}
      {yearTicks(months).map((t) => (
        <text key={t.i} x={x(t.i)} y={H - 4} textAnchor="middle" className="font-mono" style={{ fill: 'var(--muted)', fontSize: 9 }}>
          {t.label}
        </text>
      ))}
    </svg>
  )
}

/** Underwater chart: how far below its last high each strategy was. 0% at the top. */
export function PainLines({ lines, months }: { lines: Line[]; months: string[] }) {
  const H = 78
  const worst = Math.min(-0.2, ...lines.flatMap((l) => l.values))
  const x = (i: number) => (i / (months.length - 1)) * W
  const y = (v: number) => 4 + (v / worst) * (H - 14)
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Drop from the previous high for each strategy">
      {[-0.25, -0.5, -0.75].filter((v) => v >= worst).map((v) => (
        <g key={v}>
          <line x1={0} x2={W} y1={y(v)} y2={y(v)} style={{ stroke: 'var(--hairline)', strokeWidth: 1 }} />
          <text x={2} y={y(v) - 2} className="font-mono" style={{ fill: 'var(--muted)', fontSize: 9 }}>
            {Math.round(v * 100)}%
          </text>
        </g>
      ))}
      {lines.map((l) => (
        <path
          key={l.id}
          d={l.values.map((v, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join(' ')}
          style={{ fill: 'none', stroke: l.color, strokeWidth: 1.2, opacity: 0.9 }}
        />
      ))}
    </svg>
  )
}
