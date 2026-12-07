/**
 * The rule holds a mix of funds per tier: uptrend + calm (75% UPRO + 25% VOO), uptrend + turbulent
 * (100% VOO), downtrend (50% VOO + 50% SGOV). The Lambda sends every mix and the current one with
 * each signal. Older rows fall back: before tiers, `risk_on` picked mix_on / mix_off; before mixes,
 * the rule was SSO / VOO.
 */

export type Mix = Record<string, number>

export type Tier = 'up' | 'turbulent' | 'down'

export const UNLEVERED = 'VOO'
export const T_BILLS = 'SGOV'
/** 1x S&P funds that count as VOO for the plan (same exposure, no need to swap one for another). */
export const UNLEVERED_EQUIVALENTS = new Set(['VOO', 'SPY', 'IVV', 'SPLG', 'SPYM'])
/** Short Treasury-bill funds that count as SGOV. */
export const T_BILL_EQUIVALENTS = new Set(['SGOV', 'BIL', 'SHV'])
/** Leverage of the S&P funds the rule has ever held. */
const LEVERAGE: Record<string, number> = { SSO: 2, UPRO: 3, SPXL: 3 }
export const LEVERAGED_TICKERS = new Set(Object.keys(LEVERAGE))
/** S&P exposure per fund (T-bills have none). */
const exposureOf = (t: string): number => (T_BILL_EQUIVALENTS.has(t) ? 0 : (LEVERAGE[t] ?? 1))

export const LEGACY_MIX_ON: Mix = { SSO: 1 }
export const DEFAULT_MIX_OFF: Mix = { [UNLEVERED]: 1 }

/** The fund a holding counts as: every 1x S&P fund is "VOO", every T-bill fund is "SGOV". */
export const bucketOf = (ticker: string): string =>
  UNLEVERED_EQUIVALENTS.has(ticker) ? UNLEVERED : T_BILL_EQUIVALENTS.has(ticker) ? T_BILLS : ticker

/** Money the rule manages: leveraged S&P funds it has held, 1x S&P funds and T-bill funds. */
export const isSleeveTicker = (t: string): boolean =>
  LEVERAGED_TICKERS.has(t) || UNLEVERED_EQUIVALENTS.has(t) || T_BILL_EQUIVALENTS.has(t)

export const isLeveraged = (ticker: string): boolean => LEVERAGED_TICKERS.has(ticker)

type MixSource = {
  risk_on: boolean
  mix_on?: Mix | null
  mix_off?: Mix | null
  mix_mid?: Mix | null
  mix?: Mix | null
  tier?: Tier | null
  calm?: boolean | null
}

export function mixesOf(signal: Omit<MixSource, 'risk_on'>): { on: Mix; mid: Mix; off: Mix } {
  return { on: signal.mix_on ?? LEGACY_MIX_ON, mid: signal.mix_mid ?? { [UNLEVERED]: 1 }, off: signal.mix_off ?? DEFAULT_MIX_OFF }
}

/** The tier the rule is in. Rows from before tiers only had the trend: up or down. */
export const tierOf = (signal: Pick<MixSource, 'risk_on' | 'tier'>): Tier => signal.tier ?? (signal.risk_on ? 'up' : 'down')

export function mixForTier(signal: Omit<MixSource, 'risk_on'>, tier: Tier): Mix {
  const { on, mid, off } = mixesOf(signal)
  return tier === 'up' ? on : tier === 'turbulent' ? mid : off
}

/** What the rule holds right now. */
export function currentMix(signal: MixSource): Mix {
  return signal.mix ?? mixForTier(signal, tierOf(signal))
}

/** What the rule would hold if the trend flipped at the next confirmed close (swings stay as they are). */
export function mixAfterTrendFlip(signal: MixSource): Mix {
  if (signal.risk_on) return mixForTier(signal, 'down')
  return mixForTier(signal, signal.calm === false ? 'turbulent' : 'up')
}

/** Kept for older call sites: the mix on the other side of the trend. */
export const otherMix = mixAfterTrendFlip

/** Funds in the mix, biggest weight first. */
export const mixEntries = (mix: Mix): [string, number][] => Object.entries(mix).sort((a, b) => b[1] - a[1])

/** Times the S&P, e.g. 2.5 for 75% UPRO + 25% VOO. */
export const mixLeverage = (mix: Mix): number => Object.entries(mix).reduce((sum, [t, w]) => sum + w * exposureOf(t), 0)

export const leverageText = (mix: Mix): string => `${+mixLeverage(mix).toFixed(2)}x`

/** Share of the mix in leveraged funds, 0..1. */
export const leveragedWeight = (mix: Mix): number =>
  Object.entries(mix).reduce((sum, [t, w]) => sum + (isLeveraged(t) ? w : 0), 0)

/** "75% UPRO + 25% VOO", or just "VOO" for a single fund. */
export function mixLabel(mix: Mix): string {
  const entries = mixEntries(mix)
  if (entries.length === 1) return entries[0]![0]
  return entries.map(([t, w]) => `${Math.round(w * 100)}% ${t}`).join(' + ')
}

/** Short form for tight spots: "UPRO + VOO" or "VOO". */
export const mixTickers = (mix: Mix): string => mixEntries(mix).map(([t]) => t).join(' + ')
