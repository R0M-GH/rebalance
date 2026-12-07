import { Vial } from '@/components/vial'
import { fundName, marketDay, pct } from '@/lib/format'
import { currentMix, leverageText, mixAfterTrendFlip, mixEntries, mixTickers, tierOf } from '@/lib/mix'
import type { StoredSignal } from '@/lib/repo'

const TIER_STYLE = {
  up: { label: '▲ Uptrend, calm', color: 'text-mint' },
  turbulent: { label: '◆ Uptrend, turbulent', color: 'text-act' },
  down: { label: '▼ Downtrend', color: 'text-cool' },
} as const

/** What to hold, the live level, and one sentence of why. */
export function Hero({ signal }: { signal: StoredSignal }) {
  const mix = currentMix(signal)
  const entries = mixEntries(mix)
  const held = mixTickers(mix)
  const next = mixTickers(mixAfterTrendFlip(signal))
  const tier = tierOf(signal)
  const lead = entries[0]![0]
  const detail = entries.length > 1 ? entries.map(([t, w]) => `${Math.round(w * 100)}% ${t}`).join(' · ') : fundName(lead)
  const since = signal.last_flip_date ? marketDay(signal.last_flip_date, { month: 'short', day: 'numeric', year: 'numeric' }) : null
  const distance = pct(Math.abs(signal.spy_vs_ma_pct)).replace(/^[+−]/, '')
  return (
    <section className="card overflow-hidden p-5">
      <div className="flex items-center gap-2">
        <p className="label">Hold</p>
        <span className={`text-[11px] font-semibold uppercase tracking-wide ${TIER_STYLE[tier].color}`}>
          {TIER_STYLE[tier].label} · {leverageText(mix)}
        </span>
      </div>
      <div className="mt-1 flex items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[56px] font-semibold leading-none tracking-tight">{lead}</p>
          <p className="mt-2 text-[15px] text-muted">{detail}</p>
        </div>
        <Vial pending={signal.pending_days} confirm={signal.confirm_days} riskOn={signal.risk_on} className="mb-1 w-36 shrink-0" />
      </div>
      <p className="mt-5 border-t border-hairline pt-4 text-[14px] leading-relaxed text-muted">
        The S&amp;P closed <span className="text-fg">{distance}</span> {signal.spy_vs_ma_pct > 0 ? 'above' : 'below'} its 200-day average.{' '}
        {signal.pending_days > 0 ? (
          <>
            That&apos;s <span className="text-fg">{signal.pending_days} of {signal.confirm_days}</span> closes toward {next}; until it
            confirms, the rule stays in {held}.
          </>
        ) : since ? (
          <>
            In {held} since <span className="text-fg">{since}</span>.
          </>
        ) : null}
      </p>
    </section>
  )
}
