/**
 * The rule holds a mix of funds on each side of the switch, e.g. 75% UPRO + 25% VOO in uptrends
 * and 100% VOO in downtrends. The Lambda sends both mixes with every signal; rows stored before
 * mixes existed fall back to the old single-fund rule (SSO / VOO).
 */

export type Mix = Record<string, number>

export const UNLEVERED = 'VOO'
/** 1x S&P funds that count as VOO for the plan (same exposure, no need to swap one for another). */
export const UNLEVERED_EQUIVALENTS = new Set(['VOO', 'SPY', 'IVV', 'SPLG', 'SPYM'])
/** Leverage of the S&P funds the rule has ever held. */
const LEVERAGE: Record<string, number> = { SSO: 2, UPRO: 3, SPXL: 3 }
export const LEVERAGED_TICKERS = new Set(Object.keys(LEVERAGE))

export const LEGACY_MIX_ON: Mix = { SSO: 1 }
export const DEFAULT_MIX_OFF: Mix = { [UNLEVERED]: 1 }

/** The fund a holding counts as: every 1x S&P fund is "VOO". */
export const bucketOf = (ticker: string): string => (UNLEVERED_EQUIVALENTS.has(ticker) ? UNLEVERED : ticker)

/** S&P money the rule manages: any leveraged S&P fund it has held, plus the 1x S&P funds. */
export const isSleeveTicker = (t: string): boolean => LEVERAGED_TICKERS.has(t) || UNLEVERED_EQUIVALENTS.has(t)

export const isLeveraged = (ticker: string): boolean => LEVERAGED_TICKERS.has(ticker)

type MixSource = { risk_on: boolean; mix_on?: Mix | null; mix_off?: Mix | null }

export function mixesOf(signal: Omit<MixSource, 'risk_on'>): { on: Mix; off: Mix } {
  return { on: signal.mix_on ?? LEGACY_MIX_ON, off: signal.mix_off ?? DEFAULT_MIX_OFF }
}

/** What the rule holds right now. */
export function currentMix(signal: MixSource): Mix {
  const { on, off } = mixesOf(signal)
  return signal.risk_on ? on : off
}

/** What the rule would hold after the next flip. */
export function otherMix(signal: MixSource): Mix {
  const { on, off } = mixesOf(signal)
  return signal.risk_on ? off : on
}

/** Funds in the mix, biggest weight first. */
export const mixEntries = (mix: Mix): [string, number][] => Object.entries(mix).sort((a, b) => b[1] - a[1])

/** Times the S&P, e.g. 2.5 for 75% UPRO + 25% VOO. */
export const mixLeverage = (mix: Mix): number =>
  Object.entries(mix).reduce((sum, [t, w]) => sum + w * (LEVERAGE[t] ?? 1), 0)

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
