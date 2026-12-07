import type { MetadataRoute } from 'next'

/** Makes the Home Screen icon a real app; on iPhone only that app can receive Web Push. */
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: 'Rebalance',
    short_name: 'Rebalance',
    description: 'The S&P trend rule, and exactly what to trade.',
    id: '/',
    start_url: '/',
    scope: '/',
    display: 'standalone',
    background_color: '#0a0e0d',
    theme_color: '#0a0e0d',
    icons: [
      { src: '/icons/icon-192.png', sizes: '192x192', type: 'image/png', purpose: 'any' },
      { src: '/icons/icon-512.png', sizes: '512x512', type: 'image/png', purpose: 'any' },
      { src: '/icons/maskable-512.png', sizes: '512x512', type: 'image/png', purpose: 'maskable' },
      { src: '/icon.svg', sizes: 'any', type: 'image/svg+xml' },
    ],
  }
}
