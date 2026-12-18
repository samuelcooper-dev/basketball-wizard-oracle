import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { Badge } from '@/components/ui/8bit/badge'
import { Button } from '@/components/ui/8bit/button'
import { periodLabel, RATING_RULES, type Rated } from '@/lib/plays'

const PAGE = 200
const isSub = (p: Rated) => /substitution/i.test(p.ty)

const LEVEL = {
  big: 'border-gold bg-gold/10',
  notable: 'border-purple-light bg-purple/10',
  normal: 'border-transparent',
} as const

export default function CombatLog({ plays, homeId, home, away }: { plays: Rated[]; homeId: number; home: string; away: string }) {
  const box = useRef<HTMLDivElement>(null)
  const [pinned, setPinned] = useState(true)
  const [subs, setSubs] = useState(false)
  const [limit, setLimit] = useState(PAGE)
  const heldAt = useRef(0)

  const shown = useMemo(() => plays.filter((p) => subs || !isSub(p)), [plays, subs])
  const visible = shown.slice(Math.max(0, shown.length - limit))

  useLayoutEffect(() => {
    const el = box.current
    if (pinned && el) el.scrollTop = el.scrollHeight
  }, [shown.length, pinned, limit])

  useEffect(() => { if (!pinned) heldAt.current = heldAt.current || shown.length; else heldAt.current = 0 }, [pinned, shown.length])

  const onScroll = () => {
    const el = box.current
    if (!el) return
    const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 32
    if (atBottom !== pinned) { heldAt.current = atBottom ? 0 : shown.length; setPinned(atBottom) }
  }
  const resume = () => { setPinned(true); const el = box.current; if (el) el.scrollTop = el.scrollHeight }
  const unseen = pinned ? 0 : Math.max(0, shown.length - heldAt.current)

  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="text-xs text-dim">{plays.length} plays. {pinned ? 'Following the action.' : 'Paused while you read.'}</p>
        <Button type="button" size="sm" variant="outline" font="normal" className="font-sans!" aria-pressed={subs} onClick={() => setSubs((s) => !s)}>{subs ? 'Hide substitutions' : 'Show substitutions'}</Button>
      </div>
      <div className="relative">
        <div ref={box} onScroll={onScroll} tabIndex={0} role="log" aria-label="Combat log of plays, newest at the bottom"
          className="max-h-[28rem] min-h-48 overflow-y-auto border-2 border-border bg-background p-1 focus-visible:outline-2 focus-visible:outline-ring">
          {shown.length > visible.length && (
            <div className="p-1 text-center"><Button type="button" size="sm" variant="ghost" font="normal" className="font-sans!" onClick={() => setLimit((l) => l + PAGE)}>Show {Math.min(PAGE, shown.length - visible.length)} earlier plays</Button></div>
          )}
          {visible.length === 0 && <p className="p-3 text-sm text-dim">No plays yet. They appear once the game starts.</p>}
          <ol className="space-y-px">
            {visible.map((p) => {
              const isHome = p.tm === homeId
              const team = p.tm ? (isHome ? home : away) : ''
              return (
                <li key={p.n} className={`flex gap-2 border-l-4 px-2 py-1 text-sm ${LEVEL[p.level]}`}>
                  <span className="w-16 shrink-0 font-mono text-xs text-dim tabular-nums">{periodLabel(p.p)} {p.c}</span>
                  <span className="min-w-0 flex-1">
                    {team && <span className={`mr-1 font-mono text-xs font-bold ${isHome ? 'text-cyan' : 'text-purple-light'}`}>{team}</span>}
                    <span className={p.sc ? 'font-semibold text-foreground' : 'text-foreground/90'}>{p.tx}</span>
                    {p.tags.map((t) => <Badge key={t} font="normal" variant={p.level === 'big' ? 'default' : 'secondary'} className="ml-1 align-middle">{t}</Badge>)}
                  </span>
                  <span className="shrink-0 font-mono text-xs tabular-nums text-dim">{p.as}-{p.hs}</span>
                </li>
              )
            })}
          </ol>
        </div>
        {!pinned && (
          <Button type="button" size="sm" font="normal" className="absolute bottom-2 right-3 font-sans!" onClick={resume}>
            {unseen > 0 ? `${unseen} new, resume` : 'Resume following'}
          </Button>
        )}
      </div>
      <p className="text-xs text-dim">Score at the end of each line is {away} then {home}. Highlights use simple rules, not a model: {RATING_RULES}</p>
    </div>
  )
}
