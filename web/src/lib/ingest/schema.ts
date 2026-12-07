import { z } from 'zod'

/** Mirror of rebalance/v2/handler.py::build_payload (PAYLOAD_VERSION 1). */

const finite = z.number().finite()
const isoDate = z.string().regex(/^\d{4}-\d{2}-\d{2}$/)
const ticker = z.string().regex(/^[A-Z.]{1,10}$/)

const mixSchema = z
  .record(ticker, z.number().min(0).max(1))
  .refine((m) => Object.keys(m).length >= 1 && Object.keys(m).length <= 4, { message: 'a mix holds 1 to 4 funds' })
  .refine((m) => Math.abs(Object.values(m).reduce((a, b) => a + b, 0) - 1) < 1e-6, { message: 'mix weights must sum to 1' })

const tierSchema = z.enum(['up', 'turbulent', 'down'])

export const signalSchema = z.object({
  as_of: isoDate,
  risk_on: z.boolean(),
  hold_ticker: ticker,
  spy_close: finite,
  spy_ma200: finite,
  spy_vs_ma_pct: finite,
  pending_days: z.number().int().min(0).max(50),
  confirm_days: z.number().int().min(1).max(50),
  last_flip_date: isoDate.nullable(),
  ma_window: z.number().int().positive(),
  /** SPY price the next close must beat (or stay under): the mean of the last 199 closes. */
  line_next: finite.nullable().optional(),
  /** Target weights in uptrends / downtrends, e.g. {UPRO: 0.75, VOO: 0.25}. Absent before the 2.5x rule. */
  mix_on: mixSchema.nullable().optional(),
  mix_off: mixSchema.nullable().optional(),
  /** Three tiers (from 2026-12-07): the uptrend + turbulent mix, the current mix and tier, and the swing signal. */
  mix_mid: mixSchema.nullable().optional(),
  mix: mixSchema.nullable().optional(),
  tier: tierSchema.nullable().optional(),
  calm: z.boolean().nullable().optional(),
  /** Daily swings over the last 20 sessions, % a year, and the calm limit. */
  vol20: finite.nullable().optional(),
  vol_limit: finite.nullable().optional(),
  vol_pending: z.number().int().min(0).max(50).nullable().optional(),
})

export const flipSchema = z.object({
  date: isoDate,
  to: ticker,
  until: isoDate.nullable(),
  /** % change of the uptrend mix over the stretch (bought at the flip, left to drift). */
  lev_pct: finite.nullable().optional(),
  /** Same, for the single-fund rule before 2026-12-06. */
  sso_pct: finite.nullable().optional(),
  voo_pct: finite.nullable(),
})

export const positionSchema = z.object({
  ticker,
  shares: finite,
  value_usd: finite.nullable(),
  cost_basis_usd: finite.nullable(),
})

export const accountSchema = z.object({
  name: z.string().max(80),
  kind: z.enum(['roth', 'traditional_ira', 'agentic', 'individual']),
  cash_usd: finite.nullable(),
  positions: z.array(positionSchema).max(500),
})

/** Last ~260 sessions for the trend chart; arrays are parallel. */
export const trendSchema = z
  .object({
    dates: z.array(isoDate).max(400),
    spy: z.array(finite).max(400),
    ma: z.array(finite).max(400),
    on: z.array(z.union([z.literal(0), z.literal(1)])).max(400),
  })
  .refine((t) => t.spy.length === t.dates.length && t.ma.length === t.dates.length && t.on.length === t.dates.length, {
    message: 'trend arrays must be the same length',
  })

export const payloadSchema = z.object({
  version: z.literal(1),
  generated_at: z.string().datetime({ offset: true }),
  signal: signalSchema,
  prices: z.record(ticker, finite),
  flips: z.array(flipSchema).max(50),
  trend: trendSchema.nullable().optional(),
  holdings: z
    .object({
      source: z.string().max(40),
      synced_at: z.string().datetime({ offset: true }),
      accounts: z.array(accountSchema).max(20),
    })
    .nullable(),
  sync_error: z.enum(['not_configured', 'reauth_required', 'sync_failed']).nullable(),
})

/** Mirror of rebalance/v2/handler.py::build_live_payload: intraday check, never changes the signal. */
export const livePayloadSchema = z.object({
  version: z.literal(1),
  kind: z.literal('live'),
  generated_at: z.string().datetime({ offset: true }),
  live: z
    .object({
      at: z.string().datetime({ offset: true }),
      spy: finite,
      line: finite,
      prices: z.record(ticker, finite),
      preview: z
        .object({
          risk_on: z.boolean(),
          pending_days: z.number().int().min(0).max(50),
          flips: z.boolean(),
          spy_vs_ma_pct: finite,
          tier: tierSchema.optional(),
          calm: z.boolean().optional(),
          vol_pending: z.number().int().min(0).max(50).optional(),
          vol20: finite.optional(),
        })
        .nullable(),
    })
    .nullable(),
  holdings: payloadSchema.shape.holdings,
  sync_error: payloadSchema.shape.sync_error,
})

export type LivePayload = z.infer<typeof livePayloadSchema>
export type Live = NonNullable<LivePayload['live']>
export type Signal = z.infer<typeof signalSchema>
export type Flip = z.infer<typeof flipSchema>
export type Trend = z.infer<typeof trendSchema>
export type Account = z.infer<typeof accountSchema>
export type Payload = z.infer<typeof payloadSchema>
