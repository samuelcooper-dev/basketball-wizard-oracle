import { getAccuracy, MIN_CLAIM, type GameRecord } from '@/lib/data'
import { useAsync } from '@/hooks/useAsync'
import { Badge } from '@/components/ui/8bit/badge'
import { Skeleton } from '@/components/ui/8bit/skeleton'

const fmt = (r?: GameRecord) => (r ? `${r.wins} to ${r.losses}${r.rate !== null ? ` (${(r.rate * 100).toFixed(1)}%)` : ''}` : 'no data')

/** Game pick records for the headline model. Live and backfilled are never merged. No leader is named. */
export default function RecordStrip() {
  const acc = useAsync(getAccuracy, [])
  if (acc.status === 'loading') return <Skeleton className="h-16 w-full" />
  if (acc.status === 'error') return <p className="text-sm text-dim">The record is unavailable right now.</p>
  const live = acc.data.live.models.statistical?.games?.record
  const back = acc.data.backfilled.models.statistical?.games?.record
  const nLive = live ? live.wins + live.losses : 0
  const nBack = back ? back.wins + back.losses : 0
  return (
    <section aria-label="Game pick record" className="grid gap-2 border-2 border-border bg-card p-3 text-sm sm:grid-cols-2">
      <div>
        <Badge font="normal" variant="secondary">Live</Badge>
        <p className="mt-1">Statistical model picks, frozen before tipoff: <span className="font-semibold">{fmt(live)}</span> over {nLive} games.</p>
        <p className="text-xs text-dim">{nLive < MIN_CLAIM ? `Under ${MIN_CLAIM} graded games, so no verdict is drawn.` : 'Enough games to read, with the usual noise.'}</p>
      </div>
      <div>
        <Badge font="normal" variant="secondary">Backfilled backtest</Badge>
        <p className="mt-1">Walk-forward replay {acc.data.backfilled.from} to {acc.data.backfilled.to}: <span className="font-semibold">{fmt(back)}</span> over {nBack} games.</p>
        <p className="text-xs text-dim">A replay on past games, not a live record. The Elo baseline is within noise of it.</p>
      </div>
    </section>
  )
}
