import { expect, test } from 'vitest'
// @ts-expect-error plain .mjs script without types
import { makeHash } from '../../../scripts/hash-password.mjs'
import { verifyPassword } from './password'

test('the hash script output verifies with the app (formats stay in step)', async () => {
  const hash = makeHash('correct horse battery', 1000)
  expect(await verifyPassword('correct horse battery', hash)).toBe(true)
  expect(await verifyPassword('wrong horse battery', hash)).toBe(false)
})
