import { timingSafeEqual } from 'node:crypto'
import { NextResponse, type NextRequest } from 'next/server'
import { env } from '@/lib/env'
import { staleNotice } from '@/lib/notify/decide'
import { dispatch } from '@/lib/notify/dispatch'
import * as repo from '@/lib/repo'

/** Vercel Cron, once each evening: pings if the AWS job went quiet on a weekday. */

export const dynamic = 'force-dynamic'

function authorized(header: string | null): boolean {
  const expected = Buffer.from(`Bearer ${env.cronSecret()}`)
  const given = Buffer.from(header ?? '')
  return given.length === expected.length && timingSafeEqual(given, expected)
}

function easternDay(now: Date): { date: string; weekday: number } {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: 'America/New_York',
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    weekday: 'short',
  }).formatToParts(now)
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? ''
  const weekday = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(get('weekday'))
  return { date: `${get('year')}-${get('month')}-${get('day')}`, weekday }
}

export async function GET(request: NextRequest) {
  if (!authorized(request.headers.get('authorization'))) {
    return NextResponse.json({ ok: false, error: 'unauthorized' }, { status: 401 })
  }
  const now = new Date()
  const { date, weekday } = easternDay(now)
  const status = await repo.syncStatus()
  const notice = staleNotice(status.last_ingest_at, now, date, weekday)
  const sent = notice ? await dispatch([notice]) : []
  return NextResponse.json({ ok: true, stale: notice != null, sent })
}
