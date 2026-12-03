import { SignJWT, jwtVerify } from 'jose'

/**
 * Session = signed JWT (HS256) in an HttpOnly cookie, so middleware on the Edge can
 * reject a request without a database round trip. Ported from Nexus.
 */

export const SESSION_COOKIE = 'rebalance_session'
export const SESSION_MAX_AGE_SECONDS = 60 * 60 * 24 * 30

const ISSUER = 'rebalance'
const AUDIENCE = 'rebalance-app'

function secretKey(): Uint8Array {
  // Read directly (not via env.ts) because middleware runs on the Edge, where server-only modules are not allowed.
  const secret = process.env.AUTH_SECRET
  if (!secret || secret.length < 32) throw new Error('AUTH_SECRET is missing or shorter than 32 characters')
  return new TextEncoder().encode(secret)
}

export async function createSessionToken(subject: string): Promise<string> {
  return new SignJWT({})
    .setProtectedHeader({ alg: 'HS256' })
    .setSubject(subject)
    .setIssuer(ISSUER)
    .setAudience(AUDIENCE)
    .setIssuedAt()
    .setExpirationTime(`${SESSION_MAX_AGE_SECONDS}s`)
    .sign(secretKey())
}

/** The subject if the token is valid, else null. Algorithm pinned to block `alg: none`. */
export async function verifySessionToken(token: string | undefined): Promise<string | null> {
  if (!token) return null
  try {
    const { payload } = await jwtVerify(token, secretKey(), {
      issuer: ISSUER,
      audience: AUDIENCE,
      algorithms: ['HS256'],
    })
    return typeof payload.sub === 'string' ? payload.sub : null
  } catch {
    return null
  }
}

export function sessionCookieOptions(maxAge: number = SESSION_MAX_AGE_SECONDS) {
  return {
    httpOnly: true,
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax' as const,
    path: '/',
    maxAge,
  }
}
