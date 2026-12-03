// Prints an AUTH_PASSWORD_HASH value. Reads the password from a hidden prompt (or stdin), never from argv,
// so it doesn't land in shell history.   npm run auth:hash
// Format must match src/lib/auth/password.ts: pbkdf2.sha512.<iterations>.<salt-b64>.<hash-b64>
import { pbkdf2Sync, randomBytes } from 'node:crypto'
import { fileURLToPath } from 'node:url'

export const ITERATIONS = 210_000

export function makeHash(password, iterations = ITERATIONS) {
  const salt = randomBytes(16)
  const hash = pbkdf2Sync(password, salt, iterations, 64, 'sha512')
  return `pbkdf2.sha512.${iterations}.${salt.toString('base64')}.${hash.toString('base64')}`
}

async function readHidden(prompt) {
  if (!process.stdin.isTTY) {
    let data = ''
    for await (const chunk of process.stdin) data += chunk
    return data.replace(/\r?\n$/, '')
  }
  process.stderr.write(prompt)
  process.stdin.setRawMode(true)
  process.stdin.resume()
  process.stdin.setEncoding('utf8')
  return new Promise((resolve) => {
    let value = ''
    process.stdin.on('data', (ch) => {
      if (ch === '\r' || ch === '\n' || ch === '\u0004') {
        process.stdin.setRawMode(false)
        process.stdin.pause()
        process.stderr.write('\n')
        resolve(value)
      } else if (ch === '\u0003') {
        process.exit(130)
      } else if (ch === '\u007f') {
        value = value.slice(0, -1)
      } else {
        value += ch
      }
    })
  })
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const password = await readHidden('Password: ')
  if (password.length < 12) {
    process.stderr.write('Use at least 12 characters.\n')
    process.exit(1)
  }
  process.stdout.write(makeHash(password) + '\n')
}
