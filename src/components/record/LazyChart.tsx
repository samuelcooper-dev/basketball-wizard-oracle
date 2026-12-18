import { Suspense, useEffect, useRef, useState, type ReactNode } from 'react'
import { Skeleton } from '@/components/ui/8bit/skeleton'

/** Mounts its children only when near the viewport, with a fixed-height placeholder so nothing shifts.
 *  The chart library is a separate chunk, so it is only downloaded and run when a chart is about to be seen. */
export default function LazyChart({ height, children }: { height: string; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const [near, setNear] = useState(typeof IntersectionObserver === 'undefined')
  useEffect(() => {
    const el = ref.current
    if (!el || near) return
    const io = new IntersectionObserver((e) => { if (e.some((x) => x.isIntersecting)) { setNear(true); io.disconnect() } }, { rootMargin: '300px' })
    io.observe(el)
    return () => io.disconnect()
  }, [near])
  return (
    <div ref={ref} className={height}>
      {near ? <Suspense fallback={<Skeleton className="h-full w-full" />}>{children}</Suspense> : <Skeleton className="h-full w-full" />}
    </div>
  )
}
