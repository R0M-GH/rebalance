import { PushDevice } from '@/components/push-device'
import { Shell } from '@/components/shell'
import { logout } from '@/lib/actions/auth'
import { requireUserId } from '@/lib/auth'
import { env } from '@/lib/env'
import { ago, moment } from '@/lib/format'
import * as repo from '@/lib/repo'
import { withDb } from '@/lib/db'

export const dynamic = 'force-dynamic'

const SYNC_ERRORS: Record<string, { title: string; fix: string }> = {
  reauth_required: {
    title: 'Robinhood needs reconnecting',
    fix: 'On your laptop: python scripts/robinhood_login.py --to-aws rebalance/robinhood. Signals keep working meanwhile.',
  },
  sync_failed: { title: 'Last holdings sync failed', fix: 'Usually transient. If it keeps failing, check the Lambda logs in CloudWatch.' },
  not_configured: { title: 'Robinhood not connected', fix: 'Run scripts/robinhood_login.py --probe, then --to-aws, on your laptop.' },
}

function Row({ label, value, tone }: { label: string; value: string; tone?: 'ok' | 'warn' }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-2.5">
      <dt className="text-[14px] text-muted">{label}</dt>
      <dd className={`text-right font-mono text-[13px] ${tone === 'warn' ? 'text-act' : tone === 'ok' ? 'text-mint' : ''}`}>{value}</dd>
    </div>
  )
}

export default async function SettingsPage() {
  await requireUserId()
  const [status, devices, notices] = await withDb(() => Promise.all([repo.syncStatus(), repo.countDevices(), repo.recentNotices(8)]))
  const error = status.last_sync_error ? SYNC_ERRORS[status.last_sync_error] : null
  const ingestStale = !status.last_ingest_at || Date.now() - status.last_ingest_at.getTime() > 4 * 86_400_000

  return (
    <Shell title="Settings">
      <section className="card p-5">
        <PushDevice vapidPublicKey={env.vapidPublicKey()} devices={devices} />
      </section>

      <section className="card p-5">
        <p className="label">Connections</p>
        <dl className="mt-2 divide-y divide-hairline">
          <Row label="AWS signal job" value={ago(status.last_ingest_at)} tone={ingestStale ? 'warn' : 'ok'} />
          <Row label="Robinhood holdings" value={ago(status.last_sync_ok_at)} tone={error ? 'warn' : status.last_sync_ok_at ? 'ok' : undefined} />
        </dl>
        {error && (
          <div className="mt-3 rounded-2xl bg-act/10 p-4">
            <p className="text-[14px] font-semibold text-act">{error.title}</p>
            <p className="mt-1 text-[13px] leading-relaxed text-muted">{error.fix}</p>
          </div>
        )}
        <p className="mt-3 text-[12px] leading-relaxed text-faint">
          Robinhood is read in AWS with a read-only allowlist; its login never reaches this site. Account numbers are never stored.
        </p>
      </section>

      {notices.length > 0 && (
        <section className="card p-5">
          <p className="label">Recent notifications</p>
          <ul className="mt-2 divide-y divide-hairline">
            {notices.map((n) => (
              <li key={n.key} className="py-2.5">
                <div className="flex items-baseline justify-between gap-3">
                  <p className="text-[14px] font-medium">{n.title}</p>
                  <p className="shrink-0 text-[12px] text-faint">{moment(n.sent_at)}</p>
                </div>
                {n.error && <p className="mt-0.5 text-[12px] text-bad">Not delivered: {n.error}</p>}
              </li>
            ))}
          </ul>
        </section>
      )}

      <form action={logout}>
        <button type="submit" className="btn btn-quiet w-full">
          Sign out
        </button>
      </form>
    </Shell>
  )
}
