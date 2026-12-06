import { Shell } from '@/components/shell'
import { requireUserId } from '@/lib/auth'
import { fundName, marketDay, pct, weekdaysBetween } from '@/lib/format'
import * as repo from '@/lib/repo'
import { withDb } from '@/lib/db'

export const dynamic = 'force-dynamic'

const longDay = (iso: string) => marketDay(iso, { month: 'short', day: 'numeric', year: 'numeric' })

export default async function HistoryPage() {
  await requireUserId()
  const signal = await withDb(() => repo.latestSignal())
  const flips = signal?.flips ?? []

  return (
    <Shell title="History">
      <section className="card p-5">
        <p className="label">The rule</p>
        <p className="mt-2 text-[14px] leading-relaxed text-muted">
          Hold <span className="text-fg">SSO</span> (2x S&amp;P) while the S&amp;P is above its 200-day average. After{' '}
          {signal?.confirm_days ?? 5} closes in a row below it, switch to <span className="text-fg">VOO</span> (1x). Switch back after{' '}
          {signal?.confirm_days ?? 5} closes above. Never cash.
        </p>
        <p className="mt-3 text-[13px] text-muted">
          Simulated 1999 to now (SSO modeled before its 2006 launch, borrowing costs included): about 11%/yr vs 8% for the S&amp;P,
          roughly 1.6 switches a year, with deeper drops along the way. Compare other rules in the Lab.
        </p>
      </section>

      {flips.length === 0 ? (
        <p className="px-1 text-[14px] text-muted">No switches recorded yet.</p>
      ) : (
        <ol className="relative space-y-3">
          {flips.map((f) => {
            const end = f.until ?? signal!.as_of
            const held = f.to === 'SSO' ? f.sso_pct : f.voo_pct
            const other = f.to === 'SSO' ? f.voo_pct : f.sso_pct
            const edge = held != null && other != null ? held - other : null
            return (
              <li key={f.date} className="card p-5">
                <div className="flex items-baseline justify-between gap-3">
                  <p className="font-semibold">
                    <span className={f.to === 'SSO' ? 'text-mint' : 'text-cool'}>→ {f.to}</span>{' '}
                    <span className="font-normal text-muted">{fundName(f.to)}</span>
                  </p>
                  {f.until == null && (
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-bold uppercase ${f.to === 'SSO' ? 'bg-mint/15 text-mint' : 'bg-cool/15 text-cool'}`}
                    >
                      now
                    </span>
                  )}
                </div>
                <p className="mt-1 text-[13px] text-muted">
                  {longDay(f.date)} – {f.until ? longDay(f.until) : 'today'} · ~{weekdaysBetween(f.date, end)} trading days
                </p>
                <dl className="mt-3 grid grid-cols-3 gap-2 font-mono text-[13px]">
                  <div className="rounded-xl bg-surface-2 px-3 py-2">
                    <dt className="text-[10px] uppercase tracking-wider text-muted">SSO</dt>
                    <dd>{pct(f.sso_pct)}</dd>
                  </div>
                  <div className="rounded-xl bg-surface-2 px-3 py-2">
                    <dt className="text-[10px] uppercase tracking-wider text-muted">VOO</dt>
                    <dd>{pct(f.voo_pct)}</dd>
                  </div>
                  <div className="rounded-xl bg-surface-2 px-3 py-2">
                    <dt className="text-[10px] uppercase tracking-wider text-muted">Rule edge</dt>
                    <dd className={edge == null ? '' : edge >= 0 ? 'text-mint' : 'text-bad'}>{pct(edge)}</dd>
                  </div>
                </dl>
              </li>
            )
          })}
        </ol>
      )}
      <p className="px-1 text-[12px] leading-relaxed text-muted">
        Rule edge = what the held fund did minus what the other one did over the same stretch. Whipsaws show up as negative edges; they
        are the cost of the rule, and the long stretches pay for them.
      </p>
    </Shell>
  )
}
