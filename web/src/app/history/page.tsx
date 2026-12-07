import { Shell } from '@/components/shell'
import { requireUserId } from '@/lib/auth'
import { marketDay, pct, weekdaysBetween } from '@/lib/format'
import { isLeveraged, leverageText, mixesOf, mixLabel, mixTickers } from '@/lib/mix'
// The switch list follows the trend signal (200-day); swing-only changes show on Today and in pushes.
import * as repo from '@/lib/repo'
import { withDb } from '@/lib/db'

export const dynamic = 'force-dynamic'

const longDay = (iso: string) => marketDay(iso, { month: 'short', day: 'numeric', year: 'numeric' })

export default async function HistoryPage() {
  await requireUserId()
  const signal = await withDb(() => repo.latestSignal())
  const flips = signal?.flips ?? []
  const { on, mid, off } = mixesOf(signal ?? {})
  const confirm = signal?.confirm_days ?? 5
  const limit = Math.round(signal?.vol_limit ?? 25)
  const tiers = [
    { name: 'Uptrend, calm', when: `S&P above its 200-day average, daily swings under ${limit}% a year`, mix: on },
    { name: 'Uptrend, turbulent', when: `Above the average, but swings over ${limit}% a year`, mix: mid },
    { name: 'Downtrend', when: 'S&P below its 200-day average', mix: off },
  ]

  return (
    <Shell title="History">
      <section className="card p-5">
        <p className="label">The rule</p>
        <ul className="mt-3 space-y-2">
          {tiers.map((t) => (
            <li key={t.name} className="rounded-2xl bg-surface-2 px-3.5 py-2.5">
              <div className="flex items-baseline justify-between gap-3">
                <p className="text-[14px] font-medium">{t.name}</p>
                <p className="font-mono text-[12px] text-muted">{leverageText(t.mix)}</p>
              </div>
              <p className="text-[13px] text-muted">
                {mixLabel(t.mix)} · {t.when}
              </p>
            </li>
          ))}
        </ul>
        <p className="mt-3 text-[13px] leading-relaxed text-muted">
          Each signal needs {confirm} closes in a row to change, so one wild day never moves it. Swings are measured over the last 20
          sessions. Between switches the mix is left to drift.
        </p>
        <p className="mt-3 text-[13px] text-muted">
          Simulated 1928 to now, with dividends, fees and borrowing costs (leveraged funds modeled before they launched): about 17%/yr
          in 1928–98 and 13%/yr since 1999, vs 11% and 8% for the S&amp;P, with a worst drop near −50% since 1999. A one-day crash
          still hits the 2.5x tier hard. The rule held 2x SSO until Dec 2026. Compare other rules in the Lab.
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
                    <dt className="truncate text-[10px] uppercase tracking-wider text-muted">{f.lev_pct != null ? mixTickers(off) : 'VOO'}</dt>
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
        drift). Past stretches are shown as if today&apos;s uptrend and downtrend mixes had been held; turbulent spells inside an
        uptrend aren&apos;t split out here. Whipsaws show up as negative edges; they
        are the cost of the rule, and the long stretches pay for them.
      </p>
    </Shell>
  )
}
