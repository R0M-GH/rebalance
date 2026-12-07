import type { Live } from './ingest/schema'

/**
 * Wording for the live "if it closed now" preview. Pure, so it is unit tested.
 * The signal only moves on the real close; this is a preview of it.
 */

type Preview = NonNullable<Live['preview']>
type Now = { risk_on: boolean; pending_days: number; confirm_days: number }

/** Quotes older than this are not shown as "now". */
export const LIVE_FRESH_MS = 90 * 60_000

export function previewSentence(now: Now, preview: Preview, nextLabel: string, heldLabel: string): string {
  if (preview.flips) return `the rule would switch to ${nextLabel} (close ${now.confirm_days} of ${now.confirm_days}).`
  if (preview.pending_days > now.pending_days) {
    return `the count would go to ${preview.pending_days} of ${now.confirm_days} toward ${nextLabel}.`
  }
  if (now.pending_days > 0 && preview.pending_days === 0) return `the count would reset; the rule stays in ${heldLabel}.`
  return `nothing would change; the rule stays in ${heldLabel}.`
}

export const isFresh = (quoteAt: Date, now: Date = new Date()): boolean => now.getTime() - quoteAt.getTime() <= LIVE_FRESH_MS
