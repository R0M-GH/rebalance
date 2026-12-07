import { TrendChart } from '@/components/trend-chart'
import { earliestSwitch } from '@/lib/freshness'
import { marketDay } from '@/lib/format'
import { currentMix, mixTickers, otherMix } from '@/lib/mix'
import type { StoredSignal } from '@/lib/repo'

const usd2 = (n: number) => n.toLocaleString('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 2 })
const shortDay = (iso: string) => marketDay(iso, { weekday: 'short', month: 'short', day: 'numeric' })

/** Six-month chart plus the one number that matters for tomorrow: the price the next close must beat. */
export function WatchCard({ signal }: { signal: StoredSignal }) {
  const { pending_days: pending, confirm_days: confirm, risk_on: riskOn, line_next: line } = signal
  const next = mixTickers(otherMix(signal))
  const held = mixTickers(currentMix(signal))
  const towardSide = riskOn ? 'below' : 'above'
  const dotColor = riskOn ? 'bg-cool' : 'bg-mint' // the fund the count is moving toward
  const remaining = confirm - pending
  const earliest = earliestSwitch(signal.as_of, remaining)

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
