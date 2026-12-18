import { useEffect, useMemo, useRef, useState } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/8bit/alert'
import { Button } from '@/components/ui/8bit/button'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/8bit/empty'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import GameCard from '@/components/GameCard'
import RecordStrip from '@/components/RecordStrip'
import { getPredictions, getSchedule, type ScheduleGame } from '@/lib/data'
import { useAsync } from '@/hooks/useAsync'
import { ago, dayLabel } from '@/lib/format'

const etToday = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
const STALE_HOURS = 30

function addDays(d: string, n: number) {
  const x = new Date(`${d}T12:00:00Z`)
  x.setUTCDate(x.getUTCDate() + n)
  return x.toISOString().slice(0, 10)
}

function Day({ date, games }: { date: string; games: ScheduleGame[] }) {
  const preds = useAsync(() => getPredictions(date), [date])
  const byId = useMemo(() => new Map(preds.status === 'ok' ? preds.data.map((p) => [p.game_id, p]) : []), [preds])
  return (
    <div className="space-y-3">
      {preds.status === 'error' && (
        <p className="text-xs text-dim">No prophecy file for {date} yet, so games show without probabilities.</p>
      )}
      <ul className="grid items-start gap-3 md:grid-cols-2">
        {games.map((g) => (
          <li key={g.id} className="min-w-0 px-1.5">
            {preds.status === 'loading' ? <Skeleton className="h-40 w-full" /> : <GameCard game={g} pred={byId.get(g.id)} />}
          </li>
        ))}
      </ul>
    </div>
  )
}

export default function Tonight() {
  const [tries, setTries] = useState(0)
  const sched = useAsync(getSchedule, [tries])
  const [picked, setPicked] = useState<string | null>(null)
  const railRef = useRef<HTMLDivElement>(null)

  const dates = useMemo(() => {
    if (sched.status !== 'ok') return []
    const today = etToday()
    const set = [...new Set(sched.data.games.map((g) => g.date))].sort()
    return set.filter((d) => d >= addDays(today, -3) && d <= addDays(today, 7))
  }, [sched])
  const today = etToday()
  const selected = picked ?? (dates.includes(today) ? today : dates.find((d) => d >= today) ?? dates[dates.length - 1] ?? today)

  useEffect(() => {
    railRef.current?.querySelector('[aria-pressed="true"]')?.scrollIntoView({ inline: 'center', block: 'nearest' })
  }, [dates.length, selected])

  if (sched.status === 'loading') return <div className="space-y-3"><Skeleton className="h-12 w-full" /><Skeleton className="h-40 w-full" /></div>
  if (sched.status === 'error') {
    return (
      <Alert variant="destructive">
        <AlertTitle>The schedule could not be loaded</AlertTitle>
        <AlertDescription>
          <p>{sched.error}. The data files may be updating. Nothing is guessed in the meantime.</p>
          <Button type="button" className="mt-2" onClick={() => { setTries((t) => t + 1) }}>Try again</Button>
        </AlertDescription>
      </Alert>
    )
  }
  const stale = (Date.now() - new Date(sched.data.generated_at).getTime()) / 36e5 > STALE_HOURS
  const games = sched.data.games.filter((g) => g.date === selected).sort((a, b) => a.tipoff_utc.localeCompare(b.tipoff_utc))
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h1 className="font-heading text-sm text-gold sm:text-base">Tonight's Prophecies</h1>
        <p className="text-xs text-dim">Schedule updated {ago(sched.data.generated_at)}</p>
      </div>
      {stale && (
        <Alert><AlertTitle>The schedule is stale</AlertTitle><AlertDescription>The nightly update has not run for over {STALE_HOURS} hours. Games and scores may be out of date.</AlertDescription></Alert>
      )}
      <nav aria-label="Date timeline">
        <div ref={railRef} className="flex gap-3 overflow-x-auto px-2 pb-3 [scrollbar-width:none]">
          {dates.map((d) => {
            const l = dayLabel(d)
            const on = d === selected
            return (
              <Button key={d} type="button" font="normal" variant={on ? 'default' : 'outline'} aria-pressed={on} onClick={() => setPicked(d)} className="shrink-0">
                <span className="flex flex-col items-center leading-tight"><span className="text-xs">{d === today ? 'Today' : l.dow}</span><span className="text-xs">{l.md}</span></span>
              </Button>
            )
          })}
        </div>
      </nav>
      {games.length === 0 ? (
        <Empty><EmptyHeader><EmptyTitle>No games on this date</EmptyTitle><EmptyDescription>Pick another day on the timeline.</EmptyDescription></EmptyHeader></Empty>
      ) : (
        <Day key={selected} date={selected} games={games} />
      )}
      <RecordStrip />
    </div>
  )
}
