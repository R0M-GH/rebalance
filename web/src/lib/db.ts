import 'server-only'
import postgres from 'postgres'
import { env } from './env'

/**
 * One pooled client per server instance. `prepare: false` because Supabase's
 * transaction pooler cannot keep prepared statements across transactions.
 * Every query names `rebalance.` explicitly; the role can reach nothing else.
 */
let client: postgres.Sql | null = null

export function sql(): postgres.Sql {
  client ??= postgres(env.databaseUrl(), { prepare: false, max: 3, idle_timeout: 20 })
  return client
}
