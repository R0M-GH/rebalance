/**
 * Is the data on screen current? Pure; all times compared as US/Eastern wall clock.
 *
 * The AWS job runs every weekday after the close (4:30 pm ET, retry 2h later) and posts even on
 * market holidays, so "fresh" means: an ingest arrived after 4 pm ET on the most recent weekday
 * whose 8 pm ET has passed.
 */

const TZ = 'America/New_York'
const RUN_FROM = '16:00'
const DUE_BY = '20:00'

type EtStamp = { date: string; time: string; weekday: number }

export function etStamp(at: Date): EtStamp {
  const parts = new Intl.DateTimeFormat('en-US', {
    timeZone: TZ,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    weekday: 'short',
    hourCycle: 'h23',
  }).formatToParts(at)
  const get = (t: string) => parts.find((p) => p.type === t)?.value ?? ''
  const weekday = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'].indexOf(get('weekday'))
  return { date: `${get('year')}-${get('month')}-${get('day')}`, time: `${get('hour')}:${get('minute')}`, weekday }
}

/** Calendar arithmetic on YYYY-MM-DD strings (UTC noon avoids DST edges). */
export function addDays(iso: string, days: number): string {
  const d = new Date(`${iso}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() + days)
  return d.toISOString().slice(0, 10)
}

const isWeekday = (iso: string) => {
  const wd = new Date(`${iso}T12:00:00Z`).getUTCDay()
  return wd !== 0 && wd !== 6
}

/** `n` weekdays after `iso` (holidays not known, so this is the earliest possible date). */
export function addWeekdays(iso: string, n: number): string {
  let d = iso
  let left = n
  while (left > 0) {
    d = addDays(d, 1)
    if (isWeekday(d)) left--
  }
  return d
}

/** The weekday whose post-close run should already have reported by `now`. */
export function dueRunDate(now: Date): string {
  const et = etStamp(now)
  let d = et.date
  if (!(isWeekday(d) && et.time >= DUE_BY)) {
    do d = addDays(d, -1)
    while (!isWeekday(d))
  }
  return d
}

export function isSignalStale(lastIngestAt: Date | null, now: Date = new Date()): boolean {
  if (!lastIngestAt) return true
  const due = dueRunDate(now)
  const got = etStamp(lastIngestAt)
  return `${got.date} ${got.time}` < `${due} ${RUN_FROM}`
}

/** Holdings older than the signal by more than this are flagged on the plan. */
export const HOLDINGS_LAG_HOURS = 12

export function isHoldingsBehind(holdingsSyncedAt: Date | null, signalReceivedAt: Date): boolean {
  if (!holdingsSyncedAt) return false
  return signalReceivedAt.getTime() - holdingsSyncedAt.getTime() > HOLDINGS_LAG_HOURS * 3_600_000
}

/** Earliest close that could complete a switch, and the first day to trade on it. */
export function earliestSwitch(asOf: string, remainingCloses: number): { close: string; trade: string } {
  const close = addWeekdays(asOf, Math.max(remainingCloses, 1))
  return { close, trade: addWeekdays(close, 1) }
}
