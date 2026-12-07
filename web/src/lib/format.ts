/** Display helpers. Market dates are plain YYYY-MM-DD strings (ET trading days). */

const TZ = 'America/New_York'

export function marketDay(iso: string, opts: Intl.DateTimeFormatOptions = { weekday: 'short', month: 'short', day: 'numeric' }): string {
  const [y, m, d] = iso.split('-').map(Number)
  return new Date(Date.UTC(y!, m! - 1, d!, 12)).toLocaleDateString('en-US', { ...opts, timeZone: 'UTC' })
}

export function moment(date: Date | null): string {
  if (!date) return 'never'
  return date.toLocaleString('en-US', { timeZone: TZ, month: 'short', day: 'numeric', hour: 'numeric', minute: '2-digit' }) + ' ET'
}

export function ago(date: Date | null, now: Date = new Date()): string {
  if (!date) return 'never'
  const mins = Math.round((now.getTime() - date.getTime()) / 60_000)
  if (mins < 2) return 'just now'
  if (mins < 60) return `${mins} min ago`
  const hours = Math.round(mins / 60)
  if (hours < 36) return `${hours}h ago`
  return `${Math.round(hours / 24)} days ago`
}

export function pct(n: number | null, digits = 1): string {
  if (n == null || !Number.isFinite(n)) return '–'
  return `${n > 0 ? '+' : n < 0 ? '−' : ''}${Math.abs(n).toFixed(digits)}%`
}

export function money(n: number | null): string {
  if (n == null || !Number.isFinite(n)) return '–'
  return n.toLocaleString('en-US', { style: 'currency', currency: 'USD', maximumFractionDigits: n >= 1000 ? 0 : 2 })
}

export function fundName(ticker: string): string {
  if (ticker === 'SSO') return '2x S&P 500'
  if (ticker === 'UPRO') return '3x S&P 500'
  if (ticker === 'SGOV') return '0–3 month T-bills'
  if (ticker === 'VOO') return 'S&P 500'
  return ticker
}

/** Trading days between two market dates, roughly (weekdays only). */
export function weekdaysBetween(from: string, to: string): number {
  const start = new Date(`${from}T12:00:00Z`)
  const end = new Date(`${to}T12:00:00Z`)
  let n = 0
  for (let d = new Date(start); d < end; d.setUTCDate(d.getUTCDate() + 1)) {
    const wd = d.getUTCDay()
    if (wd !== 0 && wd !== 6) n++
  }
  return n
}

/** "11:30 AM ET" */
export function clock(date: Date): string {
  return date.toLocaleTimeString('en-US', { timeZone: TZ, hour: 'numeric', minute: '2-digit' }) + ' ET'
}
