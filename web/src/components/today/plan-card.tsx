import { toggleTradeStep } from '@/lib/actions/trades'
import { marketDay, money } from '@/lib/format'
import { LEVERAGED, shares, type Plan, type Step } from '@/lib/plan'
import type { TradeMark } from '@/lib/repo'

/**
 * What to do today. Switch / invest plans get a tick per step; ticks only change the wording.
 * The next Robinhood sync decides whether it's really done.
 */

type ActionPlan = Extract<Plan, { status: 'switch' | 'invest' }>
type Props = {
  plan: Plan
  target: string
  planKey: string
  marks: TradeMark[]
  holdingsSyncedAt: Date | null
  holdingsBehind: boolean
}

export function PlanCard({ plan, target, planKey, marks, holdingsSyncedAt, holdingsBehind }: Props) {
  if (plan.status === 'aligned') {
    return (
      <section className="card flex items-center gap-4 p-5">
        <span className="grid size-10 shrink-0 place-items-center rounded-full bg-mint/15 text-mint">✓</span>
        <div>
          <p className="font-semibold">You&apos;re set. Nothing to do.</p>
          <p className="mt-0.5 text-[13px] text-muted">
            Your Roth&apos;s S&amp;P money is in {target}
            {plan.leveragedPct > 0 && plan.leveragedPct < 100 ? `, ${Math.round(plan.leveragedPct)}% in ${LEVERAGED}` : ''}.
          </p>
        </div>
      </section>
    )
  }
  if (plan.status === 'unknown') {
    return (
      <section className="card p-5">
        <p className="font-semibold">Keep the Roth&apos;s S&amp;P money in {target}.</p>
        <p className="mt-1 text-[13px] text-muted">Holdings haven&apos;t synced, so the exact trades can&apos;t be listed yet.</p>
      </section>
    )
  }
  return <ActionCard plan={plan} target={target} planKey={planKey} marks={marks} syncedAt={holdingsSyncedAt} behind={holdingsBehind} />
}

function ActionCard({
  plan,
  target,
  planKey,
  marks,
  syncedAt,
  behind,
}: {
  plan: ActionPlan
  target: string
  planKey: string
  marks: TradeMark[]
  syncedAt: Date | null
  behind: boolean
}) {
  const isSwitch = plan.status === 'switch'
  const isDone = (account: string, i: number) => marks.some((m) => m.account === account && m.step === i)
  const stepCount = plan.accounts.reduce((n, a) => n + a.steps.length, 0)
  const doneCount = plan.accounts.reduce((n, a) => n + a.steps.filter((_, i) => isDone(a.account, i)).length, 0)
  const allDone = stepCount > 0 && doneCount === stepCount
  const lastMark = marks.reduce<Date | null>((d, m) => (!d || m.done_at > d ? m.done_at : d), null)
  // Ticked everything, and Robinhood has synced since, but the plan still says trade: something didn't fill.
  const isUnconfirmed = allDone && syncedAt != null && lastMark != null && syncedAt > lastMark
  const isWaiting = allDone && !isUnconfirmed
  const cash = plan.accounts.reduce((sum, a) => sum + (a.steps.at(-1)?.cashUsd ?? 0), 0)
  const total = isSwitch ? plan.moveUsd + cash : plan.cashUsd

  const title = isWaiting
    ? 'Placed. Waiting on Robinhood.'
    : isUnconfirmed
      ? 'Robinhood still shows the old position'
      : isSwitch
        ? `Switch to ${target}`
        : `Put the cash in ${target}`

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
          {isSwitch
            ? 'Sell first, then buy once the sale fills. The buy uses all the money from the sale plus any cash already in the account. Market orders during market hours are fine. Tick each step as you place it.'
            : "Your positions already match the rule; this is idle cash. The rule is never in cash, so it goes into the same fund. A market order during market hours is fine."}
        </p>
      )}
    </section>
  )
}

function stepText(s: Step): string {
  if (s.action === 'sell') return `All ${s.shares != null ? shares(s.shares) + ' ' : ''}${s.ticker}`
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
