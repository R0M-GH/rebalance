import { LabExplorer } from '@/components/lab/lab-explorer'
import { Shell } from '@/components/shell'
import data from '@/data/lab.json'
import { requireUserId } from '@/lib/auth'
import type { LabData } from '@/lib/lab'

export const dynamic = 'force-dynamic'

export default async function LabPage() {
  await requireUserId()
  return (
    <Shell title="Lab" aside="backtests since 1999">
      <LabExplorer data={data as unknown as LabData} />
    </Shell>
  )
}
