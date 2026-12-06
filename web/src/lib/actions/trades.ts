'use server'

import { revalidatePath } from 'next/cache'
import { z } from 'zod'
import { requireUserId } from '@/lib/auth'
import * as repo from '@/lib/repo'
import { withDb } from '@/lib/db'

/**
 * Ticks a step of the current plan as placed (or unticks it). Purely a note to self: the next
 * Robinhood sync is still what decides whether the switch is done.
 */

const markSchema = z.object({
  planKey: z.string().regex(/^(switch|invest):[0-9a-z-]{1,20}$/),
  account: z.string().min(1).max(80),
  step: z.coerce.number().int().min(0).max(20),
  done: z.enum(['true', 'false']),
})

export async function toggleTradeStep(formData: FormData): Promise<void> {
  await requireUserId()
  const parsed = markSchema.safeParse({
    planKey: formData.get('planKey'),
    account: formData.get('account'),
    step: formData.get('step'),
    done: formData.get('done'),
  })
  if (!parsed.success) return
  const { planKey, account, step, done } = parsed.data
  await withDb(() => repo.setTradeMark(planKey, account, step, done === 'true'))
  revalidatePath('/')
}
