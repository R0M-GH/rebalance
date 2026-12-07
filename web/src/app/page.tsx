import Link from 'next/link'
import { AppBadge } from '@/components/app-badge'
import { GrowthCard } from '@/components/growth-card'
import { Shell } from '@/components/shell'
import { Hero } from '@/components/today/hero'
import { HoldingsCard } from '@/components/today/holdings-card'
import { PlanCard } from '@/components/today/plan-card'
import { SyncBar } from '@/components/today/sync-bar'
import { WatchCard } from '@/components/today/watch-card'
import { Vial } from '@/components/vial'
import { requireUserId } from '@/lib/auth'
import { env } from '@/lib/env'
import { ago, marketDay, moment } from '@/lib/format'
import { isHoldingsBehind, isSignalStale } from '@/lib/freshness'
import { buildPlan, isSleeveTicker } from '@/lib/plan'
import * as repo from '@/lib/repo'
import { withDb } from '@/lib/db'
import { isSyncConfigured } from '@/lib/sync'

export const dynamic = 'force-dynamic'
/** "Sync now" waits for the AWS job (usually 20-40 s). */
export const maxDuration = 90

const SYNC_NOTES: Record<string, string> = {
  reauth_required: 'Robinhood needs reconnecting, so holdings may be out of date.',
  sync_failed: 'The last Robinhood sync failed, so holdings may be out of date.',
  not_configured: 'Robinhood isn’t connected, so the exact trades can’t be listed.',
}

export default async function TodayPage() {
  await requireUserId()
  const [signal, holdings, status, devices, days, live] = await withDb(() =>
    Promise.all([
      repo.latestSignal(),
      repo.latestHoldings(),
      repo.syncStatus(),
      repo.countDevices(),
      repo.sleeveDays(),
      repo.latestLive(),
    ])
  )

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
  const accounts = holdings?.accounts ?? []
  const plan = buildPlan(signal, holdings ? accounts : null, signal.prices, kinds)
  const needsAction = plan.status === 'switch' || plan.status === 'invest'
  const planKey = `${plan.status}:${signal.last_flip_date ?? 'start'}`
  const marks = needsAction ? await withDb(() => repo.tradeMarks(planKey)) : []
  const isStale = isSignalStale(status.last_ingest_at)
  // Empty accounts (e.g. a spare Roth with nothing in it) are hidden.
  const sleeveAccounts = accounts.filter(
    (a) => kinds.includes(a.kind) && (a.positions.some((p) => isSleeveTicker(p.ticker)) || (a.cash_usd ?? 0) >= 1)
  )
  const syncNote = status.last_sync_error ? SYNC_NOTES[status.last_sync_error] : null

  return (
    <Shell
      title="Today"
      aside={
        <span className={isStale ? 'text-act' : undefined} title={`Updated ${moment(status.last_ingest_at)}`}>
          {marketDay(signal.as_of)} close{isStale && ' · job missed'}
        </span>
      }
    >
      <AppBadge isOn={needsAction} />
      {isStale && (
        <p className="px-1 text-[13px] leading-relaxed text-act">
          No new signal since {moment(status.last_ingest_at)}. The AWS job missed its run, so this may be out of date.{' '}
          <Link href="/settings" className="underline underline-offset-2">
            Details
          </Link>
        </p>
      )}
      <Hero signal={signal} />
      <SyncBar syncedLabel={ago(holdings?.synced_at ?? null)} isConfigured={isSyncConfigured()} />
      <PlanCard
        plan={plan}
        planKey={planKey}
        marks={marks}
        holdingsSyncedAt={holdings?.synced_at ?? null}
        holdingsBehind={isHoldingsBehind(holdings?.synced_at ?? null, signal.received_at)}
      />
      {syncNote && (
        <p className="px-1 text-[13px] text-act">
          {syncNote}{' '}
          <Link href="/settings" className="underline underline-offset-2">
            Fix
          </Link>
        </p>
      )}
      <WatchCard signal={signal} live={live} />
      {sleeveAccounts.length > 0 && <GrowthCard days={days} accounts={sleeveAccounts} prices={signal.prices} />}
      {sleeveAccounts.length > 0 && holdings && (
        <HoldingsCard accounts={sleeveAccounts} prices={signal.prices} syncedAt={holdings.synced_at} />
      )}
      {devices === 0 && (
        <Link href="/settings" className="block px-1 py-2 text-[13px] text-muted underline-offset-2 hover:underline">
          Turn on notifications so you hear about switches →
        </Link>
      )}
    </Shell>
  )
}
