'use server'

import { revalidatePath } from 'next/cache'
import { requireUserId } from '@/lib/auth'
import { withDb } from '@/lib/db'
import * as repo from '@/lib/repo'
import { runLiveSync } from '@/lib/sync'

/** "Sync now" on Today: run the AWS job's live check, then re-render with what it stored. */

export type SyncNowResult = { ok: true } | { ok: false; error: string }

/** One manual sync a minute: each one is a Robinhood session and a market-data fetch. */
const MIN_SECONDS_BETWEEN = 60

export async function syncNow(): Promise<SyncNowResult> {
  await requireUserId()
  try {
    if (!(await withDb(() => repo.claimManualSync(MIN_SECONDS_BETWEEN)))) {
      return { ok: false, error: 'Synced under a minute ago. Try again shortly.' }
    }
  } catch (error) {
    console.error('sync now: rate-limit check failed', error)
    return { ok: false, error: 'Could not reach the database. Try again.' }
  }
  const result = await runLiveSync()
  revalidatePath('/')
  if (result.ok) return { ok: true }
  return {
    ok: false,
    error: result.error === 'not_configured' ? 'Sync now isn’t set up on this deployment.' : 'The sync didn’t finish. Try again in a minute.',
  }
}
