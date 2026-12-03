import 'server-only'
import { cookies } from 'next/headers'
import { redirect } from 'next/navigation'
import { sql } from '@/lib/db'
import { env } from '@/lib/env'
import { SESSION_COOKIE, verifySessionToken } from './session'
import { verifyPassword } from './password'

/** Single owner, one password, one session cookie (the Nexus model). */
export const OWNER_ID = 'owner'

export async function getUserId(): Promise<string | null> {
  const store = await cookies()
  return verifySessionToken(store.get(SESSION_COOKIE)?.value)
}

/** For pages and server actions. Middleware is the first gate, never the only one. */
export async function requireUserId(): Promise<string> {
  const userId = await getUserId()
  if (!userId) redirect('/login')
  return userId
}

const LOCKOUT_WINDOW_MINUTES = 15
const MAX_FAILURES_PER_IP = 10
/** Across all IPs: rotating addresses can't buy more guesses. Worst case it locks the owner out for 15 min. */
const MAX_FAILURES_GLOBAL = 30

export async function isRateLimited(ip: string): Promise<boolean> {
  const [row] = await sql()<{ ip_n: number; all_n: number }[]>`
    select count(*) filter (where ip = ${ip})::int as ip_n, count(*)::int as all_n
    from rebalance.auth_attempts
    where not succeeded and created_at > now() - make_interval(mins => ${LOCKOUT_WINDOW_MINUTES})`
  // Called after beginAttempt, so the counts include the attempt in progress.
  return (row?.ip_n ?? 0) > MAX_FAILURES_PER_IP || (row?.all_n ?? 0) > MAX_FAILURES_GLOBAL
}

/**
 * Records the attempt as a failure *before* the password is checked, so parallel guesses
 * can't all slip under the limit while PBKDF2 runs. Returns the row id to mark on success.
 */
export async function beginAttempt(ip: string): Promise<number> {
  await sql()`delete from rebalance.auth_attempts where created_at < now() - interval '1 day'`
  const [row] = await sql()<{ id: number }[]>`
    insert into rebalance.auth_attempts (ip, succeeded) values (${ip}, false) returning id`
  return Number(row!.id)
}

export async function markSucceeded(id: number, ip: string): Promise<void> {
  await sql()`update rebalance.auth_attempts set succeeded = true where id = ${id}`
  await sql()`delete from rebalance.auth_attempts where ip = ${ip} and not succeeded`
}

export async function verifyOwnerPassword(password: string): Promise<boolean> {
  return verifyPassword(password, env.authPasswordHash())
}

/** Vercel's proxy sets x-forwarded-for; the first hop is the client. */
export function clientIpFrom(headers: Headers): string {
  const forwarded = headers.get('x-forwarded-for')
  if (forwarded) return forwarded.split(',')[0]!.trim()
  return headers.get('x-real-ip') ?? 'unknown'
}
