'use client'

import { Vial } from '@/components/vial'

/** The home-screen app has no back button, so a failed load needs its own way out. */
export default function ErrorPage({ reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="mx-auto flex min-h-dvh max-w-md flex-col items-center justify-center gap-4 px-6 text-center">
      <Vial pending={0} confirm={5} className="w-36 opacity-70" />
      <p className="text-[17px] font-semibold">Couldn&apos;t load right now.</p>
      <p className="text-[14px] text-muted">Usually a brief database hiccup. Your data is fine.</p>
      <button type="button" onClick={reset} className="btn btn-primary mt-2 min-w-40">
        Try again
      </button>
    </main>
  )
}
