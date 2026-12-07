import { NextResponse, type NextRequest } from 'next/server'
import { SESSION_COOKIE, verifySessionToken } from '@/lib/auth/session'

/**
 * Route gate (must live in src/, or Next silently ignores it and every route is public).
 * First line of defence only: pages and actions also call requireUserId().
 *
 * Public on purpose, each authenticating itself:
 *   /api/ingest, /api/ingest/live  HMAC signature from the AWS Lambda
 *   /api/cron    bearer CRON_SECRET from Vercel Cron
 */
const PUBLIC_PATHS = ['/login', '/api/ingest', '/api/cron']

export async function middleware(request: NextRequest) {
  const { pathname } = request.nextUrl
  if (PUBLIC_PATHS.some((p) => pathname === p || pathname.startsWith(`${p}/`))) {
    return NextResponse.next()
  }

  const token = request.cookies.get(SESSION_COOKIE)?.value
  if (await verifySessionToken(token)) return NextResponse.next()

  if (pathname.startsWith('/api/')) {
    return NextResponse.json({ error: 'unauthorized' }, { status: 401 })
  }
  const url = request.nextUrl.clone()
  url.pathname = '/login'
  url.search = ''
  if (pathname !== '/') url.searchParams.set('next', pathname)
  const response = NextResponse.redirect(url)
  if (token) response.cookies.set(SESSION_COOKIE, '', { path: '/', maxAge: 0 })
  return response
}

export const config = {
  matcher: ['/((?!_next/static|_next/image|favicon.ico|manifest.webmanifest|sw.js|icon.svg|apple-icon.png|icons/).*)'],
}
