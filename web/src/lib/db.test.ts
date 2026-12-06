import { describe, expect, test, vi } from 'vitest'

vi.mock('server-only', () => ({}))
vi.mock('postgres', () => ({ default: vi.fn(() => ({ end: vi.fn(() => Promise.resolve()) })) }))
vi.mock('./env', () => ({ env: { databaseUrl: () => 'postgres://x' } }))

const { withDb, DbTimeoutError } = await import('./db')

describe('withDb', () => {
  test('returns the result when the database answers', async () => {
    await expect(withDb(async () => 42, 50)).resolves.toBe(42)
  })

  test('a stalled call is retried once on a fresh pool', async () => {
    let calls = 0
    const fn = () => (++calls === 1 ? new Promise<number>(() => undefined) : Promise.resolve(7))
    await expect(withDb(fn, 30)).resolves.toBe(7)
    expect(calls).toBe(2)
  })

  test('two stalls in a row give up with a timeout error instead of hanging', async () => {
    await expect(withDb(() => new Promise(() => undefined), 20)).rejects.toBeInstanceOf(DbTimeoutError)
  })

  test('real query errors are not retried', async () => {
    let calls = 0
    await expect(
      withDb(async () => {
        calls++
        throw new Error('syntax error')
      }, 50)
    ).rejects.toThrow('syntax error')
    expect(calls).toBe(1)
  })
})
