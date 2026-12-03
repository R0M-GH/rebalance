/**
 * Password hashing and verification.
 *
 * Uses PBKDF2 via Web Crypto rather than bcrypt or argon2, because those need
 * native bindings that will not load in Next's Edge runtime. Web Crypto is
 * available in Node, Edge and the browser alike.
 *
 * The stored format is self-describing so the cost can be raised later without
 * invalidating an existing hash:
 *
 *   pbkdf2.sha512.<iterations>.<salt-b64>.<hash-b64>
 *
 * Separated by '.', not the conventional '$' used by bcrypt and argon2. This
 * value lives in .env, and Next runs dotenv *expansion* over that file, so
 * every '$sha512', '$210000' and '$<salt>' would be read as a variable
 * reference and expand to an empty string — silently turning a valid hash into
 * an unusable one and rejecting the correct password. '.' cannot be expanded.
 */

const ALGORITHM = 'SHA-512'
/** OWASP's 2023 floor for PBKDF2-HMAC-SHA512. Also throttles brute force:
 *  each verification costs real CPU, so guesses cannot be cheap. */
export const DEFAULT_ITERATIONS = 210_000
const KEY_LENGTH_BITS = 512
const SALT_BYTES = 16

function toBase64(bytes: Uint8Array): string {
  return Buffer.from(bytes).toString('base64')
}

function fromBase64(value: string): Uint8Array {
  return new Uint8Array(Buffer.from(value, 'base64'))
}

async function derive(
  password: string,
  salt: Uint8Array,
  iterations: number
): Promise<Uint8Array> {
  const key = await crypto.subtle.importKey(
    'raw',
    new TextEncoder().encode(password),
    'PBKDF2',
    false,
    ['deriveBits']
  )
  const bits = await crypto.subtle.deriveBits(
    { name: 'PBKDF2', salt: salt as BufferSource, iterations, hash: ALGORITHM },
    key,
    KEY_LENGTH_BITS
  )
  return new Uint8Array(bits)
}

/** Produces a storable hash string. Used by `npm run auth:hash`. */
export async function hashPassword(
  password: string,
  iterations: number = DEFAULT_ITERATIONS
): Promise<string> {
  const salt = crypto.getRandomValues(new Uint8Array(SALT_BYTES))
  const hash = await derive(password, salt, iterations)
  return `pbkdf2.sha512.${iterations}.${toBase64(salt)}.${toBase64(hash)}`
}

/**
 * Constant-time comparison.
 *
 * A plain `===` on secrets leaks how many leading bytes matched through timing,
 * which is enough to reconstruct a value byte by byte. Always compares the full
 * width, and folds a length mismatch into the result rather than returning
 * early.
 */
function timingSafeEqual(a: Uint8Array, b: Uint8Array): boolean {
  let diff = a.length ^ b.length
  const max = Math.max(a.length, b.length)
  for (let i = 0; i < max; i++) {
    diff |= (a[i] ?? 0) ^ (b[i] ?? 0)
  }
  return diff === 0
}

/** Verifies a candidate against a stored hash. Never throws on malformed input. */
export async function verifyPassword(
  password: string,
  storedHash: string
): Promise<boolean> {
  try {
    const parts = storedHash.split('.')
    if (parts.length !== 5) return false

    const [scheme, algorithm, iterationsRaw, saltB64, hashB64] = parts
    if (scheme !== 'pbkdf2' || algorithm !== 'sha512' || !saltB64 || !hashB64) return false

    const iterations = Number(iterationsRaw)
    // Guard the cost parameter: a hash claiming a billion iterations would
    // otherwise hang the request, turning a bad env value into a DoS.
    if (!Number.isInteger(iterations) || iterations < 1000 || iterations > 5_000_000) {
      return false
    }

    const expected = fromBase64(hashB64)
    const actual = await derive(password, fromBase64(saltB64), iterations)
    return timingSafeEqual(actual, expected)
  } catch {
    return false
  }
}
