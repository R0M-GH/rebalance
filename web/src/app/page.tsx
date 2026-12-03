import { Shell } from '@/components/shell'
import { Vial } from '@/components/vial'
import { requireUserId } from '@/lib/auth'
import { env } from '@/lib/env'
import { ago, fundName, marketDay, money, pct } from '@/lib/format'
import type { Account } from '@/lib/ingest/schema'
import { buildPlan, isSleeveTicker, LEVERAGED, shares, UNLEVERED_EQUIVALENTS, type Plan, type Step } from '@/lib/plan'
import * as repo from '@/lib/repo'

export const dynamic = 'force-dynamic'

export default async function TodayPage() {
  await requireUserId()
  const [signal, holdings, status] = await Promise.all([repo.latestSignal(), repo.latestHoldings(), repo.syncStatus()])

  if (!signal) {
    return (
      <Shell title="Today">
        <section className="card p-6 text-center">
          <Vial pending={0} confirm={5} className="mx-auto w-48" />
          <p className="mt-5 font-medium">Waiting for the first signal</p>
          <p className="mt-1 text-sm text-muted">The AWS job reports after each market close.</p>
        </section>
      </Shell>
    )
  }

  const kinds = env.sleeveAccountKinds()
  const plan = buildPlan(signal, holdings?.accounts ?? null, signal.prices, kinds)
  // Empty accounts (e.g. a spare Roth with nothing in it) are hidden.
  const sleeveAccounts = (holdings?.accounts ?? []).filter(
    (a) => kinds.includes(a.kind) && (a.positions.some((p) => isSleeveTicker(p.ticker)) || (a.cash_usd ?? 0) >= 1)
  )

  return (
    <Shell title="Today" aside={<>{marketDay(signal.as_of)} close</>}>
      <Hero signal={signal} />
      <PlanCard plan={plan} target={signal.hold_ticker} />
      <Watch pending={signal.pending_days} confirm={signal.confirm_days} riskOn={signal.risk_on} />
      {sleeveAccounts.length > 0 && <Holdings accounts={sleeveAccounts} prices={signal.prices} syncedAt={holdings!.synced_at} />}
      {status.last_sync_error === 'reauth_required' && (
        <p className="px-1 text-[13px] text-act">Robinhood needs reconnecting, so holdings may be stale. See Settings.</p>
      )}
    </Shell>
  )
}

function Hero({ signal }: { signal: repo.StoredSignal }) {
  const above = signal.spy_vs_ma_pct > 0
  return (
    <section className="card overflow-hidden p-5">
      <div className="flex items-center gap-2">
        <p className="label">Hold</p>
        <span className={`text-[11px] font-semibold uppercase tracking-wide ${signal.risk_on ? 'text-mint' : 'text-cool'}`}>
          {signal.risk_on ? '▲ Leveraged · 2x' : '▼ Defensive · 1x'}
        </span>
      </div>
      <div className="mt-1 flex items-end justify-between gap-4">
        <div>
          <p className="font-mono text-[56px] font-semibold leading-none tracking-tight">{signal.hold_ticker}</p>
          <p className="mt-2 text-[15px] text-muted">{fundName(signal.hold_ticker)}</p>
        </div>
        <Vial pending={signal.pending_days} confirm={signal.confirm_days} riskOn={signal.risk_on} className="mb-1 w-36 shrink-0" />
      </div>
      <p className="mt-5 border-t border-hairline pt-4 text-[14px] leading-relaxed text-muted">
        The S&amp;P closed <span className="text-fg">{pct(Math.abs(signal.spy_vs_ma_pct)).replace(/^[+−]/, '')}</span>{' '}
        {above ? 'above' : 'below'} its 200-day average
        {signal.last_flip_date ? (
          <>
            . In {signal.hold_ticker} since <span className="text-fg">{marketDay(signal.last_flip_date, { month: 'short', day: 'numeric', year: 'numeric' })}</span>.
          </>
        ) : (
          '.'
        )}
      </p>
    </section>
  )
}

function PlanCard({ plan, target }: { plan: Plan; target: string }) {
  if (plan.status === 'aligned') {
    return (
      <section className="card flex items-center gap-4 p-5">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-mint/15 text-mint">✓</span>
        <div>
          <p className="font-semibold">You&apos;re set. Nothing to do.</p>
          <p className="mt-0.5 text-[13px] text-muted">
            {money(plan.sleeveUsd)} sleeve, {Math.round(plan.leveragedPct)}% in {LEVERAGED}.
          </p>
        </div>
      </section>
    )
  }
  if (plan.status === 'unknown') {
    return (
      <section className="card p-5">
        <p className="font-semibold">Keep the Roth&apos;s S&amp;P money in {target}.</p>
        <p className="mt-1 text-[13px] text-muted">Holdings haven&apos;t synced, so I can&apos;t check your positions yet.</p>
      </section>
    )
  }
  const isSwitch = plan.status === 'switch'
  const title = isSwitch ? `Switch to ${target}` : `Put the cash in ${target}`
  const total = isSwitch ? plan.moveUsd + plan.accounts.reduce((sum, a) => sum + (a.steps.at(-1)?.cashUsd ?? 0), 0) : plan.cashUsd
  return (
    <section className="card border-act/40 p-5">
      <div className="flex items-center justify-between gap-3">
        <p className="text-[17px] font-semibold text-act">{title}</p>
        <p className="font-mono text-[13px] text-muted">{money(total)}</p>
      </div>
      <ol className="mt-4 space-y-4">
        {plan.accounts.map(({ account, steps }) => (
          <li key={account}>
            <p className="label mb-2">{account}</p>
            <ul className="space-y-2">
              {steps.map((s, i) => (
                <li key={i} className="flex items-center gap-3 rounded-2xl bg-surface-2 px-4 py-3">
                  <span className="font-mono text-[12px] text-faint">{i + 1}</span>
                  <span
                    className={`rounded-full px-2 py-0.5 text-[12px] font-bold uppercase ${s.action === 'sell' ? 'bg-bad/15 text-bad' : 'bg-mint/15 text-mint'}`}
                  >
                    {s.action}
                  </span>
                  <span className="flex-1 font-medium">{stepText(s)}</span>
                  <span className="font-mono text-[13px] text-muted">~{money(s.usd)}</span>
                </li>
              ))}
            </ul>
          </li>
        ))}
      </ol>
      <p className="mt-4 text-[13px] leading-relaxed text-muted">
        {isSwitch
          ? 'Sell first, then buy once the sale fills. The buy uses all the money from the sale plus any cash already sitting in the account. Market orders during market hours are fine; any time the next trading day works.'
          : "Your positions already match the rule; this is just idle cash. The rule is never in cash, so it goes into the same fund. A market order during market hours is fine."}
      </p>
    </section>
  )
}

function stepText(s: Step): string {
  if (s.action === 'sell') return `All ${s.shares != null ? shares(s.shares) + ' ' : ''}${s.ticker}`
  const cash = s.cashUsd ?? 0
  const fromSale = s.usd - cash
  if (cash > 0 && fromSale >= 1) return `${s.ticker} with the sale + ${money(cash)} cash`
  if (cash > 0) return `${s.ticker} with the ${money(cash)} cash`
  return `${s.ticker} with the sale money`
}

function Watch({ pending, confirm, riskOn }: { pending: number; confirm: number; riskOn: boolean }) {
  const side = riskOn ? 'below' : 'above'
  const next = riskOn ? 'VOO' : 'SSO'
  return (
    <section className="card flex items-center justify-between gap-4 p-5">
      <div>
        <p className="label">Rule watch</p>
        <p className="mt-1 text-[14px] text-muted">
          {pending === 0 ? (
            <>Steady. A switch takes {confirm} closes in a row {side} the 200-day.</>
          ) : (
            <>
              <span className="text-fg">
                {pending} of {confirm}
              </span>{' '}
              closes {side} the 200-day. At {confirm}, the plan moves to {next}.
            </>
          )}
        </p>
      </div>
      <div className="flex shrink-0 gap-1.5" aria-hidden>
        {Array.from({ length: confirm }, (_, i) => (
          <span key={i} className={`size-2.5 rounded-full ${i < pending ? 'bg-act' : 'bg-hairline'}`} />
        ))}
      </div>
    </section>
  )
}

function Holdings({ accounts, prices, syncedAt }: { accounts: Account[]; prices: Record<string, number>; syncedAt: Date }) {
  return (
    <section className="card p-5">
      <div className="flex items-baseline justify-between">
        <p className="label">Holdings</p>
        <p className="text-[12px] text-faint">synced {ago(syncedAt)}</p>
      </div>
      <div className="mt-3 space-y-4">
        {accounts.map((a) => (
          <div key={a.name}>
            <p className="text-[13px] font-semibold text-muted">{a.name}</p>
            <ul className="mt-1 divide-y divide-hairline">
              {a.positions
                .filter((p) => p.ticker === LEVERAGED || UNLEVERED_EQUIVALENTS.has(p.ticker))
                .map((p) => (
                  <li key={p.ticker} className="flex items-baseline justify-between py-2">
                    <span className="font-mono font-semibold">{p.ticker}</span>
                    <span className="font-mono text-[13px] text-muted">
                      {shares(p.shares)} sh · <span className="text-fg">{money(p.value_usd ?? (prices[p.ticker] ?? 0) * p.shares)}</span>
                    </span>
                  </li>
                ))}
              {a.cash_usd != null && a.cash_usd >= 1 && (
                <li className="flex items-baseline justify-between py-2">
                  <span className="text-[14px] text-muted">Cash</span>
                  <span className="font-mono text-[13px]">{money(a.cash_usd)}</span>
                </li>
              )}
            </ul>
          </div>
        ))}
      </div>
    </section>
  )
}
