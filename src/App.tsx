import { lazy, Suspense, useState } from 'react'
import Shell from '@/components/Shell'
import StartScreen from '@/components/StartScreen'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import { ROUTES, usePath } from '@/lib/router'
import { readStore } from '@/lib/store'

const Tonight = lazy(() => import('@/pages/Tonight'))
const Arena = lazy(() => import('@/pages/Arena'))
const Record = lazy(() => import('@/pages/Record'))
const Versus = lazy(() => import('@/pages/Versus'))
const ComingSoon = lazy(() => import('@/pages/ComingSoon'))

export default function App() {
  const path = usePath()
  // Deep links (a friend sends an Arena link) skip the start screen. Only the front door shows it.
  const [entered, setEntered] = useState(readStore('session', 'bwo.entered') === '1' || window.location.pathname !== '/')
  if (!entered) return <StartScreen onEnter={() => setEntered(true)} />
  const route = ROUTES.find((r) => r.path === path)
  return (
    <Shell>
      <Suspense fallback={<Skeleton className="h-40 w-full" />}>
        {path === '/' || path === '/tonight' ? <Tonight /> : path === '/arena' ? <Arena /> : path === '/record' ? <Record /> : path === '/versus' ? <Versus /> : <ComingSoon title={route?.label ?? 'Lost page'} />}
      </Suspense>
    </Shell>
  )
}
