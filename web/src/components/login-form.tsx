'use client'

import { useActionState } from 'react'
import { useFormStatus } from 'react-dom'
import { login, type LoginState } from '@/lib/actions/auth'
import { Vial } from './vial'

function Submit() {
  const { pending } = useFormStatus()
  return (
    <button type="submit" disabled={pending} className="btn btn-primary h-[52px] w-full text-[16px]">
      {pending ? 'Checking…' : 'Enter'}
    </button>
  )
}

export function LoginForm({ next }: { next?: string }) {
  const [state, action] = useActionState<LoginState, FormData>(login, { error: null })
  return (
    <div className="flex w-full max-w-sm flex-col items-center text-center">
      <Vial pending={0} confirm={5} className="w-40" />
      <h1 className="mt-6 text-[34px] font-semibold tracking-tight">Rebalance</h1>
      <p className="mt-1 text-[15px] text-muted">Private. Read-only.</p>
      <form action={action} className="mt-8 w-full space-y-3">
        <input type="hidden" name="next" value={next ?? ''} />
        <label htmlFor="password" className="sr-only">
          Password
        </label>
        <input
          id="password"
          name="password"
          type="password"
          required
          autoFocus
          maxLength={512}
          placeholder="Password"
          autoComplete="current-password"
          className="h-[52px] w-full rounded-full border border-hairline bg-surface-1 px-5 text-base text-fg outline-none placeholder:text-faint focus:border-muted"
        />
        {state.error && (
          <p role="alert" className="text-sm text-bad">
            {state.error}
          </p>
        )}
        <Submit />
      </form>
    </div>
  )
}
