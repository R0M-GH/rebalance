import 'server-only'
import * as repo from '@/lib/repo'
import type { Notice } from './decide'
import { sendToDevices } from './webpush'

/** Claims each notice (so it is sent at most once), pushes it, and records the outcome. */
export async function dispatch(notices: Notice[]): Promise<{ key: string; devices: number }[]> {
  const results: { key: string; devices: number }[] = []
  for (const notice of notices) {
    if (!(await repo.claimNotice(notice))) continue
    const devices = await repo.pushDevices()
    const badge = notice.kind === 'flip' || notice.kind === 'reminder' || notice.kind === 'rebalance'
    const outcome = await sendToDevices(devices, { title: notice.title, body: notice.body, url: notice.url, badge })
    await repo.pruneDevices(outcome.gone, outcome.sent)
    const error = outcome.sent.length === 0 ? (outcome.errors[0] ?? 'no subscribed devices') : null
    await repo.recordNoticeResult(notice.key, outcome.sent.length, error)
    if (error) console.error(`push ${notice.key} reached no device: ${error}`)
    results.push({ key: notice.key, devices: outcome.sent.length })
  }
  return results
}
