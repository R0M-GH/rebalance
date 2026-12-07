import type { Signal } from '@/lib/ingest/schema'
import { currentMix, leverageText, leveragedWeight, type Mix, mixAfterTrendFlip, mixLabel, tierOf } from '@/lib/mix'
import { describeSteps, type Plan } from '@/lib/plan'

/**
 * Which pushes an ingest (or the watchdog) should send. Pure: the caller claims each
 * `key` in rebalance.notifications before sending, so the same event never pings twice.
 *
 * Calm by design: one push per flip, one heads-up per run toward a flip, one reminder if a
 * switch is still undone the next day, at most one rebalance nudge a month when the mix has
 * drifted far from target, and weekly nags for broken plumbing. Nothing else.
 */

export type Notice = { key: string; kind: NoticeKind; title: string; body: string; url: string }
export type NoticeKind = 'flip' | 'heads_up' | 'reminder' | 'rebalance' | 'reauth' | 'sync_failed' | 'stale' | 'test'

export type SyncError = 'not_configured' | 'reauth_required' | 'sync_failed' | null

export type DecideInput = {
  signal: Signal
  /** The stored signal for the previous market day, if any. */
  previous: Pick<Signal, 'as_of' | 'risk_on' | 'tier'> | null
  plan: Plan
  syncError: SyncError
  lastSyncOkAt: Date | null
  now: Date
}

/** Heads-up once the rule is this many closes from flipping. */
export const HEADS_UP_REMAINING = 2
export const SYNC_FAILED_GRACE_HOURS = 48
const DAY_MS = 86_400_000

/** "75% UPRO + 25% VOO (2.5x)", "VOO (1x)". */
const name = (mix: Mix) => `${mixLabel(mix)} (${leverageText(mix)})`

/** Same bucket for 7 days, so plumbing problems nag weekly, not daily. */
export function weekBucket(now: Date): number {
  return Math.floor(now.getTime() / (7 * DAY_MS))
}

function planLines(plan: Plan): string {
  if ((plan.status === 'switch' || plan.status === 'invest') && plan.accounts.length > 0) return describeSteps(plan.accounts).join('. ') + '.'
  if (plan.status === 'aligned') return 'Your Roth already matches. Nothing to trade.'
  return 'Open the app for the steps.'
}

function whyItChanged(signal: Signal, previous: Pick<Signal, 'risk_on'>): string {
  const days = signal.confirm_days
  if (signal.risk_on !== previous.risk_on) {
    return signal.risk_on
      ? `The S&P closed above its 200-day average ${days} days in a row.`
      : `The S&P closed below its 200-day average ${days} days in a row.`
  }
  const limit = Math.round(signal.vol_limit ?? 25)
  return signal.calm
    ? `Market swings stayed below ${limit}% a year for ${days} closes, so leverage goes back on.`
    : `Market swings ran above ${limit}% a year for ${days} closes, so leverage comes off.`
}

export function decide(input: DecideInput): Notice[] {
  const { signal, previous, plan, syncError, lastSyncOkAt, now } = input
  const out: Notice[] = []
  // A switch is any tier change: the trend (200-day) or, within an uptrend, the swings (20-day).
  const flipped = previous != null && previous.as_of < signal.as_of && tierOf(previous) !== tierOf(signal)

  if (flipped) {
    const why = whyItChanged(signal, previous!)
    out.push({
      key: `flip:${signal.as_of}`,
      kind: 'flip',
      title: `Switch to ${name(currentMix(signal))}`,
      body: `${why} ${planLines(plan)}`,
      url: '/',
    })
  } else if (plan.status === 'switch' && plan.reason === 'flip' && signal.last_flip_date && signal.last_flip_date < signal.as_of) {
    out.push({
      key: `reminder:${signal.last_flip_date}`,
      kind: 'reminder',
      title: `Still to do: switch to ${name(currentMix(signal))}`,
      body: planLines(plan),
      url: '/',
    })
  } else if (plan.status === 'switch' && plan.reason === 'drift') {
    const target = Math.round(leveragedWeight(plan.mix) * 100)
    out.push({
      key: `rebalance:${signal.as_of.slice(0, 7)}`,
      kind: 'rebalance',
      title: 'Time to rebalance',
      body: `The leveraged part has drifted to ${Math.round(plan.leveragedPct)}% of the Roth's S&P money (target ${target}%). ${planLines(plan)}`,
      url: '/',
    })
  }

  const remaining = signal.confirm_days - signal.pending_days
  if (!flipped && signal.pending_days > 0 && remaining === HEADS_UP_REMAINING) {
    const other = name(mixAfterTrendFlip(signal))
    const side = signal.risk_on ? 'below' : 'above'
    out.push({
      key: `heads_up:${signal.as_of}`,
      kind: 'heads_up',
      title: 'Heads-up, nothing to do yet',
      body: `${signal.pending_days} of ${signal.confirm_days} closes ${side} the 200-day. ${remaining} more and the plan moves to ${other}.`,
      url: '/',
    })
  }

  if (syncError === 'reauth_required') {
    out.push({
      key: `reauth:${weekBucket(now)}`,
      kind: 'reauth',
      title: 'Reconnect Robinhood',
      body: 'The read-only connection expired, so holdings are stale. Run the login script on your laptop. Signals still work.',
      url: '/settings',
    })
  } else if (syncError === 'sync_failed') {
    const okAgo = lastSyncOkAt ? now.getTime() - lastSyncOkAt.getTime() : Infinity
    if (okAgo > SYNC_FAILED_GRACE_HOURS * 3_600_000) {
      out.push({
        key: `sync_failed:${weekBucket(now)}`,
        kind: 'sync_failed',
        title: 'Holdings sync is failing',
        body: 'Robinhood positions have not synced for 2+ days. Signals still work; check the AWS logs.',
        url: '/settings',
      })
    }
  }
  return out
}

/** Watchdog: the AWS job posts every weekday after the close. */
export const STALE_AFTER_HOURS = 12

export function staleNotice(lastIngestAt: Date | null, now: Date, etDate: string, etWeekday: number): Notice | null {
  const isWeekday = etWeekday >= 1 && etWeekday <= 5
  if (!isWeekday) return null
  const age = lastIngestAt ? now.getTime() - lastIngestAt.getTime() : Infinity
  if (age <= STALE_AFTER_HOURS * 3_600_000) return null
  return {
    key: `stale:${etDate}`,
    kind: 'stale',
    title: 'No signal today',
    body: "The AWS job didn't report after the close. Today's signal may be missing; check the Lambda.",
    url: '/settings',
  }
}
