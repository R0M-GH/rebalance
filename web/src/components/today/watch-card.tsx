import { TrendChart } from '@/components/trend-chart'
import { earliestSwitch } from '@/lib/freshness'
import { clock, marketDay } from '@/lib/format'
import { isFresh, previewSentence } from '@/lib/live'
import { currentMix, mixAfterTrendFlip, mixForTier, mixTickers } from '@/lib/mix'
import type { StoredLive, StoredSignal } from '@/lib/repo'

const usd2 = (n: number) => n.toLocaleString('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 })
const shortDay = (iso: string) => marketDay(iso, { weekday: 'short', month: 'short', day: 'numeric' })

/** Six-month chart plus the one number that matters for tomorrow: the price the next close must beat. */
export function WatchCard({ signal, live }: { signal: StoredSignal; live: StoredLive | null }) {
  const { pending_days: pending, confirm_days: confirm, risk_on: riskOn, line_next: line } = signal
  const next = mixTickers(mixAfterTrendFlip(signal))
  const held = mixTickers(currentMix(signal))
  const towardSide = riskOn ? 'below' : 'above'
  const dotColor = riskOn ? 'bg-cool' : 'bg-mint' // the fund the count is moving toward
  const remaining = confirm - pending
  const earliest = earliestSwitch(signal.as_of, remaining)
  const showLive = live?.preview != null && isFresh(live.quote_at)
  const previewTarget = live?.preview?.tier ? mixTickers(mixForTier(signal, live.preview.tier)) : next

  return (
    <section className="card p-5">
      <div className="flex items-center justify-between gap-4">
        <p className="label">Rule watch</p>
        <div className="flex shrink-0 gap-1.5" aria-label={`${pending} of ${confirm} closes toward ${next}`}>
          {Array.from({ length: confirm }, (_, i) => (
            <span key={i} className={`size-2.5 rounded-full ${i < pending ? dotColor : 'bg-hairline'}`} />
          ))}
        </div>
      </div>

      {signal.trend && (
        <div className="mt-3">
          <TrendChart trend={signal.trend} line={line} />
          <div className="mt-1 flex flex-wrap gap-x-4 gap-y-1 font-mono text-[11px] text-muted">
            <span>
              <span className="text-fg">━</span> SPY {signal.spy_close.toFixed(2)}
            </span>
            <span>┄ 200-day {signal.spy_ma200.toFixed(2)}</span>
            {line != null && (
              <span>
                <span className="text-act">┄</span> line {line.toFixed(2)}
              </span>
            )}
          </div>
        </div>
      )}

      {showLive && (
        <p className="mt-3 rounded-2xl bg-surface-2 px-3.5 py-2.5 text-[13px] leading-relaxed text-muted">
          <span className="label mr-1.5 text-act">Live</span>
          SPY <span className="font-mono text-fg">{usd2(live!.spy)}</span> at {clock(live!.quote_at)},{' '}
          {live!.spy > live!.line ? 'above' : 'below'} the line. If it closed here,{' '}
          {previewSentence(signal, live!.preview!, previewTarget, held)}
        </p>
      )}

      {signal.vol20 != null && <SwingsLine signal={signal} />}

      <p className="mt-3 text-[14px] leading-relaxed text-muted">
        {pending === 0 ? (
          <>
            Steady in {held}.{' '}
            {line != null ? (
              <>
                A close {towardSide} <span className="font-mono text-fg">{usd2(line)}</span> starts a {confirm}-day count toward {next}.
              </>
            ) : (
              <>
                A switch takes {confirm} closes in a row {towardSide} the 200-day.
              </>
            )}
          </>
        ) : (
          <>
            {remaining} more {remaining === 1 ? 'close' : 'closes'} {towardSide} the 200-day and the plan moves to {next}.
            {line != null && (
              <>
                {' '}
                Next close needs to be {towardSide} <span className="font-mono text-fg">{usd2(line)}</span>.
              </>
            )}{' '}
            Earliest: <span className="text-fg">{shortDay(earliest.close)}</span> close, trade {shortDay(earliest.trade)}.
          </>
        )}
      </p>
    </section>
  )
}

/** The second signal: how violent the last 20 sessions were, against the limit for holding leverage. */
function SwingsLine({ signal }: { signal: StoredSignal }) {
  const vol = signal.vol20!
  const limit = Math.round(signal.vol_limit ?? 25)
  const calm = signal.calm !== false
  const pending = signal.vol_pending ?? 0
  const upMix = mixTickers(mixForTier(signal, 'up'))
  const midMix = mixTickers(mixForTier(signal, 'turbulent'))
  let text: string
  if (signal.risk_on) {
    text = calm
      ? `Under the limit, so leverage stays on. ${signal.confirm_days} closes over it would move to ${midMix}.`
      : `Over the limit, so no leverage: ${signal.confirm_days} closes under it would move back to ${upMix}.`
  } else {
    text = calm
      ? `If the trend turns up, the rule buys ${upMix}.`
      : `If the trend turns up while swings are this high, the rule buys ${midMix} (no leverage yet).`
  }
  return (
    <p className="mt-3 text-[13px] leading-relaxed text-muted">
      <span className="label mr-1.5">Swings</span>
      <span className={`font-mono ${calm ? 'text-fg' : 'text-act'}`}>{vol.toFixed(1)}%</span>
      {` a year over 20 days (limit ${limit}%). ${text}`}
      {pending > 0 && ` ${pending} of ${signal.confirm_days} closes toward ${calm ? 'turbulent' : 'calm'}.`}
    </p>
  )
}
