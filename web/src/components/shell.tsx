import { Nav } from './nav'
import { RefreshOnResume } from './refresh-on-resume'

export function Shell({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <>
      <main className="mx-auto max-w-md px-4 pb-[calc(env(safe-area-inset-bottom)+88px)] pt-[calc(env(safe-area-inset-top)+20px)]">
        <header className="mb-5 flex items-baseline justify-between gap-3">
          <h1 className="text-[28px] font-semibold tracking-tight">{title}</h1>
          {aside && <div className="text-right text-[13px] text-muted">{aside}</div>}
        </header>
        <div className="space-y-3">{children}</div>
      </main>
      <Nav />
      <RefreshOnResume />
    </>
  )
}
