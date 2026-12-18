import { useState } from 'react'
import { headshot } from '@/lib/data'

/** Pixel silhouette, shown when the hotlinked headshot fails or while it has no id. */
function Silhouette() {
  return (
    <svg viewBox="0 0 8 8" className="size-full bg-muted text-purple-light" shapeRendering="crispEdges" aria-hidden>
      <path fill="currentColor" d="M3 1h2v1h1v2H5v1h1v1h1v2H1V6h1V5h1V4H2V2h1z" />
    </svg>
  )
}

export function Headshot({ id, name }: { id: number; name: string }) {
  const [bad, setBad] = useState(false)
  return (
    <span className="relative block size-8 shrink-0 sm:size-10 overflow-hidden border-2 border-border bg-muted">
      {bad ? <Silhouette /> : (
        <img src={headshot(id)} alt="" loading="lazy" decoding="async" width={40} height={40} referrerPolicy="no-referrer"
          title={name} onError={() => setBad(true)} className="size-full object-cover object-top" />
      )}
    </span>
  )
}
