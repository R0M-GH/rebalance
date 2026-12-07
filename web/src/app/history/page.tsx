import { Shell } from '@/components/shell'
import { requireUserId } from '@/lib/auth'
import { marketDay, pct, weekdaysBetween } from '@/lib/format'
import { isLeveraged, leverageText, mixesOf, mixLabel, mixTickers } from '@/lib/mix'
import * as repo from '@/lib/repo'
import { withDb } from '@/lib/db'

export const dynamic = 'force-dynamic'

const longDay = (iso: string) => marketDay(iso, { month: 'short', day: 'numeric', year: 'numeric' })

export default async function HistoryPage() {
  await requireUserId()
  const signal = await withDb(() => repo.latestSignal())
  const flips = signal?.flips ?? []
  const { on, off } = mixesOf(signal ?? {})
  const confirm = signal?.confirm_days ?? 5

  return (
    <Shell title="History">
      <section className="card p-5">
        <p className="label">The rule</p>
        <p className="mt-2 text-[14px] leading-relaxed text-muted">
          Hold <span className="text-fg">{mixLabel(on)}</span> ({leverageText(on)} the S&amp;P) while the S&amp;P is above its 200-day
          average. After {confirm} closes in a row below it, switch to <span className="text-fg">{mixLabel(off)}</span>{' '}
          <span>({leverageText(off)})</span>. Switch back after {confirm} closes above. Never cash. Between switches the mix is left
          to drift.
        </p>
        <p className="mt-3 text-[13px] text-muted">
          Simulated 1999 to now (leveraged funds modeled before they launched, fees and borrowing costs included): about 12–13%/yr vs
          8% for the S&amp;P, roughly 1.6 switches a year, with drops of 60–70% along the way. The rule held 2x SSO until Dec 2026.
          Compare other rules in the Lab.
        </p>
      </section>

      {flips.length === 0 ? (
        <p className="px-1 text-[14px] text-muted">No switches recorded yet.</p>
      ) : (
        <ol className="relative space-y-3">
          {flips.map((f) => {
            const end = f.until ?? signal!.as_of
            const up = isLeveraged(f.to)
            const levPct = f.lev_pct ?? f.sso_pct ?? null
            const levName = f.lev_pct != null ? mixTickers(on) : 'SSO'
            const held = up ? levPct : f.voo_pct
            const other = up ? f.voo_pct : levPct
            const edge = held != null && other != null ? held - other : null
            const toName = up ? (f.lev_pct != null ? mixTickers(on) : f.to) : mixTickers(off)
            return (
              <li key={f.date} className="card p-5">
                <div className="flex items-baseline justify-between gap-3">
                  <p className="font-semibold">
                    <span className={up ? 'text-mint' : 'text-cool'}>→ {toName}</span>{' '}
                    <span className="font-normal text-muted">{up ? 'leveraged' : '1x'}</span>
                  </p>
                  {f.until == null && (
                    <span
                      className={`rounded-full px-2 py-0.5 text-[11px] font-bold uppercase ${up ? 'bg-mint/15 text-mint' : 'bg-cool/15 text-cool'}`}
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
                    <dt className="truncate text-[10px] uppercase tracking-wider text-muted">{levName}</dt>
                    <dd>{pct(levPct)}</dd>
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
        Rule edge = what the rule held minus what the other side did over the same stretch (the mix bought at the switch and left to
        drift). Past stretches are shown as if today&apos;s mix had been held. Whipsaws show up as negative edges; they
        are the cost of the rule, and the long stretches pay for them.
      </p>
    </Shell>
  )
}
