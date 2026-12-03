import { ago, money, pct } from '@/lib/format'
import type { Account } from '@/lib/ingest/schema'
import { isSleeveTicker, shares } from '@/lib/plan'

/** The S&P fund positions and cash in the sleeve accounts, with gain on what was paid. */
export function HoldingsCard({ accounts, prices, syncedAt }: { accounts: Account[]; prices: Record<string, number>; syncedAt: Date }) {
  return (
    <section className="card p-5">
      <div className="flex items-baseline justify-between">
        <p className="label">Holdings</p>
        <p className="text-[12px] text-muted">synced {ago(syncedAt)}</p>
      </div>
      <div className="mt-3 space-y-4">
        {accounts.map((a) => (
          <div key={a.name}>
            <p className="text-[13px] font-semibold text-muted">{a.name}</p>
            <ul className="mt-1 divide-y divide-hairline">
              {a.positions
                .filter((p) => isSleeveTicker(p.ticker))
                .map((p) => {
                  const value = p.value_usd ?? (prices[p.ticker] ?? 0) * p.shares
                  const gainPct = p.cost_basis_usd ? (value / p.cost_basis_usd - 1) * 100 : null
                  return (
                    <li key={p.ticker} className="flex items-baseline justify-between gap-3 py-2">
                      <span className="font-mono font-semibold">{p.ticker}</span>
                      <span className="font-mono text-[13px] text-muted">
                        {shares(p.shares)} sh
                        {gainPct != null && <span className={`ml-2 ${gainPct >= 0 ? 'text-mint' : 'text-bad'}`}>{pct(gainPct)}</span>}
                        <span className="ml-2 text-fg">{money(value)}</span>
                      </span>
                    </li>
                  )
                })}
              {a.cash_usd != null && a.cash_usd >= 1 && (
                <li className="flex items-baseline justify-between py-2">
                  <span className="text-[14px] text-muted">Cash</span>
                  <span className="font-mono text-[13px]">{money(a.cash_usd)}</span>
                </li>
              )}
            </ul>
          </div>
        ))}
      </div>
    </section>
  )
}
