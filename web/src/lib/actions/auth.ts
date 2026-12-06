'use server'

import { cookies, headers } from 'next/headers'
import { redirect } from 'next/navigation'
import { OWNER_ID, beginAttempt, clientIpFrom, isRateLimited, markSucceeded, verifyOwnerPassword } from '@/lib/auth'
import { safeRedirectPath } from '@/lib/auth/redirect'
import { SESSION_COOKIE, createSessionToken, sessionCookieOptions } from '@/lib/auth/session'
import { withDb } from '@/lib/db'

export type LoginState = { error: string | null }

/** Single-owner password login (the Nexus model). Failure messages are uniform on purpose. */
export async function login(_prev: LoginState, formData: FormData): Promise<LoginState> {
  const password = formData.get('password')
  if (typeof password !== 'string' || password.length === 0) return { error: 'Enter your password.' }
  // Bound PBKDF2 work before hashing.
  if (password.length > 512) return { error: 'Incorrect password.' }

  const ip = clientIpFrom(await headers())
  // Insert first, then count: concurrent guesses all see each other.
  // withDb retries once on a stalled connection; a retry can log one extra failed attempt, which is harmless.
  const { attempt, limited } = await withDb(async () => {
    const id = await beginAttempt(ip)
    return { attempt: id, limited: await isRateLimited(ip) }
  })
  if (limited) return { error: 'Too many attempts. Try again in 15 minutes.' }
  if (!(await verifyOwnerPassword(password))) return { error: 'Incorrect password.' }
  await withDb(() => markSucceeded(attempt, ip))

  const store = await cookies()
  store.set(SESSION_COOKIE, await createSessionToken(OWNER_ID), sessionCookieOptions())
  redirect(safeRedirectPath(formData.get('next')))
}

export async function logout(): Promise<void> {
  const store = await cookies()
  store.set(SESSION_COOKIE, '', sessionCookieOptions(0))
  redirect('/login')
}
