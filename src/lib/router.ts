import { useEffect, useState } from 'react'

export const ROUTES = [
  { path: '/', label: 'Tonight' },
  { path: '/arena', label: 'The Arena' },
  { path: '/heroes', label: 'Heroes' },
  { path: '/record', label: "Oracle's Record" },
  { path: '/trials', label: 'Trials' },
  { path: '/duel', label: 'Duel' },
] as const

export function usePath(): string {
  const [path, setPath] = useState(window.location.pathname)
  useEffect(() => {
    const on = () => setPath(window.location.pathname)
    window.addEventListener('popstate', on)
    return () => window.removeEventListener('popstate', on)
  }, [])
  return path
}

export function navigate(to: string): void {
  if (to === window.location.pathname) return
  window.history.pushState({}, '', to)
  window.dispatchEvent(new PopStateEvent('popstate'))
  window.scrollTo(0, 0)
}
