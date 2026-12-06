'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'
import { FlaskConical, History, Settings, SquareActivity } from 'lucide-react'

const TABS = [
  { href: '/', label: 'Today', Icon: SquareActivity },
  { href: '/history', label: 'History', Icon: History },
  { href: '/lab', label: 'Lab', Icon: FlaskConical },
  { href: '/settings', label: 'Settings', Icon: Settings },
]

export function Nav() {
  const pathname = usePathname()
  return (
    <nav className="fixed inset-x-0 bottom-0 z-10 border-t border-hairline bg-bg/90 pb-[env(safe-area-inset-bottom)] backdrop-blur-md">
      <ul className="mx-auto flex max-w-md">
        {TABS.map(({ href, label, Icon }) => {
          const active = href === '/' ? pathname === '/' : pathname.startsWith(href)
          return (
            <li key={href} className="flex-1">
              <Link
                href={href}
                aria-current={active ? 'page' : undefined}
                className={`flex h-14 flex-col items-center justify-center gap-1 text-[11px] font-medium ${active ? 'text-fg' : 'text-faint'}`}
              >
                <Icon size={20} strokeWidth={active ? 2.2 : 1.8} className={active ? 'text-mint' : ''} />
                {label}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
