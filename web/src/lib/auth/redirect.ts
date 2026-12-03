/**
 * Post-login redirect sanitisation.
 *
 * Lives outside the 'use server' action file because modules marked
 * 'use server' may only export async functions, which would make this
 * untestable in isolation.
 */

const FALLBACK = '/'

/**
 * Returns a safe same-site path, or the fallback.
 *
 * Without this, `?next=` is an open redirect: someone sends you a genuine
 * login link that bounces to their page once you authenticate, which is
 * a credible phishing primitive precisely because the login domain is real.
 *
 * Rejected forms:
 *   https://evil.com   absolute URL
 *   //evil.com         protocol-relative
 *   /\evil.com         backslash variant; some browsers normalise it to //
 *   \/evil.com         leading backslash
 */
export function safeRedirectPath(raw: unknown): string {
  if (typeof raw !== 'string' || raw.length === 0) return FALLBACK
  if (!raw.startsWith('/')) return FALLBACK
  if (raw.startsWith('//')) return FALLBACK
  if (raw.startsWith('/\\')) return FALLBACK
  // Control characters can be used to smuggle past naive prefix checks.
  if (/[\x00-\x1f\x7f]/.test(raw)) return FALLBACK
  return raw
}
