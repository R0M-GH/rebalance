import 'server-only'

/** Required server env, read lazily so `next build` works without secrets. */
function required(name: string, minLength = 1): string {
  const value = process.env[name]
  if (!value || value.length < minLength) {
    throw new Error(`${name} is missing or shorter than ${minLength} characters`)
  }
  return value
}

export const env = {
  databaseUrl: () => required('DATABASE_URL'),
  authSecret: () => required('AUTH_SECRET', 32),
  authPasswordHash: () => required('AUTH_PASSWORD_HASH'),
  ingestSecret: () => required('INGEST_SECRET', 32),
  cronSecret: () => required('CRON_SECRET', 32),
  vapidPublicKey: () => process.env.VAPID_PUBLIC_KEY ?? '',
  vapidPrivateKey: () => process.env.VAPID_PRIVATE_KEY ?? '',
  appBaseUrl: () => process.env.APP_BASE_URL ?? 'https://rebalance.rohanmalla.com',
  sleeveAccountKinds: () =>
    (process.env.SLEEVE_ACCOUNT_KINDS ?? 'roth')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean),
}
