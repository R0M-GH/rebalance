import 'server-only'
import postgres from 'postgres'
import { env } from './env'

/**
 * One pooled client per server instance, through Supabase's SESSION pooler (port 5432).
 * Not the transaction pooler (6543): postgres.js pipelines concurrent queries on a connection and
 * the transaction pooler never answers them, so pages with parallel queries hung (reproduced
 * 2026-12-05). The shared database allows one or two connections per serverless instance.
 * Every query names `rebalance.` explicitly; the role can reach nothing else.
 *
 * Vercel freezes the instance between requests. A connection left open across a freeze can be
 * dropped silently by the network, and a query written to it then waits forever (the Today page
 * hit Vercel's 300 s limit this way). So: idle connections close after a few seconds (expired
 * timers run before the next request is handled), connections are short-lived, connecting has a
 * deadline, and `withDb` drops the pool and retries once if a call still stalls.
 */
let client: postgres.Sql | null = null

const POOL_OPTIONS = {
  prepare: false,
  max: 2,
  idle_timeout: 2,
  max_lifetime: 60,
  connect_timeout: 8,
} as const

export function sql(): postgres.Sql {
  client ??= postgres(env.databaseUrl(), POOL_OPTIONS)
  return client
}

/** Forget the pool without waiting on its sockets (they may be dead). */
export function resetPool(): void {
  const old = client
  client = null
  old?.end({ timeout: 0 }).catch(() => undefined)
}

export class DbTimeoutError extends Error {
  constructor(ms: number) {
    super(`database did not answer within ${ms} ms`)
    this.name = 'DbTimeoutError'
  }
}

const DEFAULT_DEADLINE_MS = 10_000

function deadline<T>(work: Promise<T>, ms: number): Promise<T> {
  let timer: ReturnType<typeof setTimeout> | undefined
  const timeout = new Promise<never>((_, reject) => {
    timer = setTimeout(() => reject(new DbTimeoutError(ms)), ms)
  })
  return Promise.race([work, timeout]).finally(() => clearTimeout(timer))
}

/**
 * Run `fn` (one or more queries) with a deadline. On a stall, drop the pool and try once more on
 * fresh connections. Only wrap reads or idempotent writes: a stalled first attempt may still land.
 */
export async function withDb<T>(fn: () => Promise<T>, ms: number = DEFAULT_DEADLINE_MS): Promise<T> {
  try {
    return await deadline(fn(), ms)
  } catch (error) {
    if (!(error instanceof DbTimeoutError)) throw error
    console.error('database stalled; retrying on a fresh pool')
    resetPool()
    return deadline(fn(), ms)
  }
}
