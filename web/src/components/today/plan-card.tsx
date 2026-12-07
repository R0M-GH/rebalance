import { toggleTradeStep } from '@/lib/actions/trades'
import { marketDay, money } from '@/lib/format'
import { leveragedWeight, mixLabel, mixTickers } from '@/lib/mix'
import { shares, type Plan, type Step } from '@/lib/plan'
import type { TradeMark } from '@/lib/repo'

/**
 * What to do today. Switch / invest plans get a tick per step; ticks only change the wording.
 * The next Robinhood sync decides whether it's really done.
 */

type ActionPlan = Extract<Plan, { status: 'switch' | 'invest' }>
type Props = {
  plan: Plan
  planKey: string
  marks: TradeMark[]
  holdingsSyncedAt: Date | null
  holdingsBehind: boolean
}

/** ", 81% leveraged (target 75%)" for a mix; ", 60% in SSO"-style detail only when it says something. */
function leveragedNote(plan: Extract<Plan, { status: 'aligned' }>): string {
  const target = leveragedWeight(plan.mix)
  const now = Math.round(plan.leveragedPct)
  if (target > 0 && target < 1) return `, ${now}% leveraged (target ${Math.round(target * 100)}%)`
  return now > 0 && now < 100 ? `, ${now}% leveraged` : ''
}

export function PlanCard({ plan, planKey, marks, holdingsSyncedAt, holdingsBehind }: Props) {
  if (plan.status === 'aligned') {
    return (
      <section className="card flex items-center gap-4 p-5">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-mint/15 text-mint">✓</span>
        <div>
          <p className="font-semibold">You&apos;re set. Nothing to do.</p>
          <p className="mt-0.5 text-[13px] text-muted">
            Your Roth&apos;s S&amp;P money is in {mixTickers(plan.mix)}
            {leveragedNote(plan)}.
          </p>
        </div>
      </section>
    )
  }
  if (plan.status === 'unknown') {
    return (
      <section className="card p-5">
        <p className="font-semibold">Keep the Roth&apos;s S&amp;P money in {mixLabel(plan.mix)}.</p>
        <p className="mt-1 text-[13px] text-muted">Holdings haven&apos;t synced, so the exact trades can&apos;t be listed yet.</p>
      </section>
    )
  }
  return <ActionCard plan={plan} planKey={planKey} marks={marks} syncedAt={holdingsSyncedAt} behind={holdingsBehind} />
}

function ActionCard({
  plan,
  planKey,
  marks,
  syncedAt,
  behind,
}: {
  plan: ActionPlan
  planKey: string
  marks: TradeMark[]
  syncedAt: Date | null
  behind: boolean
}) {
  const isSwitch = plan.status === 'switch'
  const isDrift = plan.status === 'switch' && plan.reason === 'drift'
  const isDone = (account: string, i: number) => marks.some((m) => m.account === account && m.step === i)
  const stepCount = plan.accounts.reduce((n, a) => n + a.steps.length, 0)
  const doneCount = plan.accounts.reduce((n, a) => n + a.steps.filter((_, i) => isDone(a.account, i)).length, 0)
  const allDone = stepCount > 0 && doneCount === stepCount
  const lastMark = marks.reduce<Date | null>((d, m) => (!d || m.done_at > d ? m.done_at : d), null)
  // Ticked everything, and Robinhood has synced since, but the plan still says trade: something didn't fill.
  const isUnconfirmed = allDone && syncedAt != null && lastMark != null && syncedAt > lastMark
  const isWaiting = allDone && !isUnconfirmed
  const cash = plan.accounts.reduce((sum, a) => sum + a.steps.reduce((s, x) => s + (x.cashUsd ?? 0), 0), 0)
  const total = isSwitch ? plan.moveUsd + cash : plan.cashUsd

  const title = isWaiting
    ? 'Placed. Waiting on Robinhood.'
    : isUnconfirmed
      ? 'Robinhood still shows the old position'
      : isDrift
        ? `Rebalance to ${mixLabel(plan.mix)}`
        : isSwitch
          ? `Switch to ${mixLabel(plan.mix)}`
          : `Put the cash in ${mixTickers(plan.mix)}`

  return (
    <section className={`card p-5 ${isWaiting ? '' : 'border-act/40'}`}>
      <div className="flex items-center justify-between gap-3">
        <p className={`text-[17px] font-semibold ${isWaiting ? 'text-fg' : 'text-act'}`}>{title}</p>
        <p className="font-mono text-[13px] text-muted">{money(total)}</p>
      </div>
      {isWaiting && <p className="mt-1 text-[13px] text-muted">Tonight&apos;s sync (about 4:30 pm ET) confirms it.</p>}
      {isUnconfirmed && (
        <p className="mt-1 text-[13px] text-muted">The last sync still has these positions. Did every order fill? Untick a step to redo it.</p>
      )}
      {behind && !allDone && syncedAt && (
        <p className="mt-1 text-[13px] text-muted">
          Based on holdings from {marketDay(syncedAt.toISOString().slice(0, 10))}. If you&apos;ve traded since, this may already be done.
        </p>
      )}

      <ol className="mt-4 space-y-4">
        {plan.accounts.map(({ account, steps }) => (
          <li key={account}>
            <p className="label mb-2">{account}</p>
            <ul className="space-y-2">
              {steps.map((s, i) => (
                <StepRow key={i} step={s} index={i} account={account} planKey={planKey} done={isDone(account, i)} />
              ))}
            </ul>
          </li>
        ))}
      </ol>

      {!allDone && (
        <p className="mt-4 text-[13px] leading-relaxed text-muted">
          {isDrift && 'Between switches the mix drifts, since UPRO moves 3x as fast as VOO. It has strayed far enough from target to reset. '}
          {isSwitch
            ? 'Sell first, then buy once the sale fills. Buy each fund by dollar amount, using the sale money plus any cash already in the account. Trade mid-day, away from the first and last 15 minutes. Use limit orders: sells at the bid, buys at the ask, so they fill right away. Not filled after a few minutes? Use a market order rather than leave the switch half-done. In a fast-falling market, sell UPRO with a market order: getting out matters more than the price. Tick each step as you place it.'
            : 'Your positions already match the rule; this is idle cash. The rule is never in cash, so it goes into the mix by dollar amount. Mid-day, with a limit at the ask.'}
        </p>
      )}
    </section>
  )
}

function stepText(s: Step): string {
  if (s.action === 'sell' && s.all) return `All ${s.shares != null ? shares(s.shares) + ' ' : ''}${s.ticker}`
  if (s.action === 'sell') return s.shares != null ? `${s.ticker}, about ${shares(s.shares)} shares` : s.ticker
  const cash = s.cashUsd ?? 0
  if (cash > 0 && s.usd - cash >= 1) return `${s.ticker} with the sale + ${money(cash)} cash`
  if (cash > 0) return `${s.ticker} with the ${money(cash)} cash`
  return `${s.ticker} with the sale money`
}

function StepRow({ step, index, account, planKey, done }: { step: Step; index: number; account: string; planKey: string; done: boolean }) {
  const label = `${step.action === 'sell' ? 'Sell' : 'Buy'} ${stepText(step)}`
  return (
    <li className={`flex items-center gap-3 rounded-2xl bg-surface-2 py-2 pl-2 pr-4 ${done ? 'opacity-60' : ''}`}>
      <form action={toggleTradeStep}>
        <input type="hidden" name="planKey" value={planKey} />
        <input type="hidden" name="account" value={account} />
        <input type="hidden" name="step" value={index} />
        <input type="hidden" name="done" value={done ? 'false' : 'true'} />
        <button
          type="submit"
          aria-label={done ? `Untick: ${label}` : `Mark placed: ${label}`}
          aria-pressed={done}
          className={`grid size-11 place-items-center rounded-full border transition-colors active:scale-95 ${
            done ? 'border-transparent bg-mint text-mint-ink' : 'border-hairline text-faint hover:border-muted'
          }`}
        >
          {done ? '✓' : <span className="font-mono text-[12px]">{index + 1}</span>}
        </button>
      </form>
      <span
        className={`rounded-full px-2 py-0.5 text-[12px] font-bold uppercase ${step.action === 'sell' ? 'bg-bad/15 text-bad' : 'bg-mint/15 text-mint'}`}
      >
        {step.action}
      </span>
      <span className={`flex-1 font-medium ${done ? 'line-through decoration-muted' : ''}`}>{stepText(step)}</span>
      <span className="font-mono text-[13px] text-muted">~{money(step.usd)}</span>
    </li>
  )
}
