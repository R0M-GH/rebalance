/**
 * Rebalance service worker: shows Web Push notifications and opens the app on tap.
 * No fetch handler and no caching on purpose: a cached page could show a stale signal.
 * Payload: { title, body, url, badge? } (src/lib/notify/webpush.ts).
 */

self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (event) => event.waitUntil(self.clients.claim()))

self.addEventListener('push', (event) => {
  let data = {}
  try {
    data = event.data ? event.data.json() : {}
  } catch {
    data = { body: event.data ? event.data.text() : '' }
  }
  // A trade to place: put a 1 on the home-screen icon (cleared when Today shows nothing to do).
  if (data.badge === true && self.navigator && typeof self.navigator.setAppBadge === 'function') {
    self.navigator.setAppBadge(1).catch(() => undefined)
  }
  // iOS revokes subscriptions whose pushes show nothing, so always show something.
  event.waitUntil(
    self.registration.showNotification(data.title || 'Rebalance', {
      body: data.body || '',
      icon: '/icons/icon-192.png',
      badge: '/icons/badge-96.png',
      tag: data.tag || undefined,
      data: { url: typeof data.url === 'string' && /^\/(?![\/\\])/.test(data.url) ? data.url : '/' },
    })
  )
})

self.addEventListener('notificationclick', (event) => {
  event.notification.close()
  const target = new URL(event.notification.data?.url || '/', self.location.origin).href
  event.waitUntil(
    (async () => {
      const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
      for (const client of windows) {
        try {
          const navigated = await client.navigate(target)
          return (navigated || client).focus()
        } catch {
          continue
        }
      }
      return self.clients.openWindow(target)
    })()
  )
})
