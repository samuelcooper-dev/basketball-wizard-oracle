import { useEffect, useState, type ReactNode } from 'react'
import { ROUTES, navigate, usePath } from '@/lib/router'
import { isMuted, subscribeAudio } from '@/lib/audio'
import { MuteToggle } from './MuteToggle'
import Footer from './Footer'

export default function Shell({ children }: { children: ReactNode }) {
  const path = usePath()
  const [muted, setM] = useState(isMuted())
  useEffect(() => subscribeAudio(() => setM(isMuted())), [])
  return (
    <div className="flex min-h-screen flex-col">
      <a href="#main" className="sr-only focus:not-sr-only focus:absolute focus:left-2 focus:top-2 focus:z-50 focus:bg-card focus:p-2">Skip to content</a>
      <header className="sticky top-0 z-30 border-b-2 border-border bg-background/95 backdrop-blur">
        <div className="mx-auto flex max-w-6xl flex-wrap items-center gap-x-3 px-3 py-2">
          <a href="/" onClick={(e) => { e.preventDefault(); navigate('/') }} aria-label="Basketball Wizard: The Oracle, Tonight" className="flex items-center gap-2">
            <img src="/brand/wizard.png" alt="" width={40} height={40} className="size-10 object-contain" />
            <span className="hidden font-heading text-[10px] leading-tight text-gold sm:block">Basketball Wizard<br />The Oracle</span>
          </a>
          <nav aria-label="Main" className="order-last flex w-full min-w-0 overflow-x-auto [scrollbar-width:none] sm:order-none sm:ml-auto sm:w-auto sm:flex-1 sm:justify-end">
            <ul className="flex gap-1">
              {ROUTES.map((r) => {
                const on = r.path === path
                return (
                  <li key={r.path}>
                    <a href={r.path} onClick={(e) => { e.preventDefault(); navigate(r.path) }} aria-current={on ? 'page' : undefined}
                      className={`block whitespace-nowrap px-2 py-2 text-xs font-medium focus-visible:outline-2 focus-visible:outline-ring ${on ? 'bg-primary text-primary-foreground' : 'text-dim hover:text-foreground'}`}>
                      {r.label}
                    </a>
                  </li>
                )
              })}
            </ul>
          </nav>
          <div className="ml-auto sm:ml-0"><MuteToggle muted={muted} /></div>
        </div>
      </header>
      <main id="main" className="mx-auto min-h-screen w-full max-w-6xl flex-1 overflow-x-clip px-4 py-4">{children}</main>
      <Footer />
    </div>
  )
}
