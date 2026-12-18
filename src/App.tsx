import { lazy, Suspense, useState } from 'react'
import Shell from '@/components/Shell'
import StartScreen from '@/components/StartScreen'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import { ROUTES, usePath } from '@/lib/router'
import { readStore } from '@/lib/store'

const Tonight = lazy(() => import('@/pages/Tonight'))
const ComingSoon = lazy(() => import('@/pages/ComingSoon'))

export default function App() {
  const [entered, setEntered] = useState(readStore('session', 'bwo.entered') === '1')
  const path = usePath()
  if (!entered) return <StartScreen onEnter={() => setEntered(true)} />
  const route = ROUTES.find((r) => r.path === path)
  return (
    <Shell>
      <Suspense fallback={<Skeleton className="h-40 w-full" />}>
        {path === '/' ? <Tonight /> : <ComingSoon title={route?.label ?? 'Lost page'} />}
      </Suspense>
    </Shell>
  )
}
