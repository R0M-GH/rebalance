import { redirect } from 'next/navigation'
import { LoginForm } from '@/components/login-form'
import { getUserId } from '@/lib/auth'

export const metadata = { title: 'Sign in · Rebalance' }

export default async function LoginPage({ searchParams }: { searchParams: Promise<{ next?: string }> }) {
  if (await getUserId()) redirect('/')
  const { next } = await searchParams
  return (
    <main className="flex min-h-dvh items-center justify-center px-6 pb-[env(safe-area-inset-bottom)] pt-[env(safe-area-inset-top)]">
      <LoginForm next={next} />
    </main>
  )
}
