import { useMemo } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/8bit/alert'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import Explorer from '@/components/record/Explorer'
import FilterBar from '@/components/record/Filters'
import Headline from '@/components/record/Headline'
import MethodsPanel from '@/components/record/MethodsPanel'
import PageNav from '@/components/record/PageNav'
import { useAsync } from '@/hooks/useAsync'
import { getAccuracyFull, getEntitiesFull, MIN_CLAIM } from '@/lib/data'
import { filtersToSearch, parseFilters, useQueryState } from '@/lib/record'

export default function Record() {
  const [search, setSearch] = useQueryState()
  const f = useMemo(() => parseFilters(search), [search])
  const acc = useAsync(getAccuracyFull, [])
  const ent = useAsync(getEntitiesFull, [])
  const entities = ent.status === 'ok' ? ent.data : null
  const cfg = acc.status === 'ok' ? acc.data.tolerances : null
  const pctText = cfg
    ? `Win if within ${(['pts', 'reb', 'ast'] as const).map((s) => `${Math.round(cfg.stats[s].percent.pct * 100)}% (${s})`).join(', ')} of the prediction, floor ${cfg.stats.pts.percent.floor}.`
    : ''
  return (
    <div className="space-y-4">
      <header className="space-y-2">
        <h1 className="font-heading text-base text-gold">Oracle's Record</h1>
        <p className="max-w-3xl text-sm text-dim">
          Every prophecy the models made, with the actual result. The live record counts only predictions frozen before tipoff. The backfilled record is a replay on past games and is shown apart from it.
        </p>
        <PageNav current="record" />
      </header>
      {acc.status === 'loading' && <Skeleton className="h-[1400px] w-full" />}
      {acc.status === 'error' && <Alert variant="destructive"><AlertTitle>The record is unavailable</AlertTitle><AlertDescription>accuracy.json could not be loaded ({acc.error}). Try again in a moment.</AlertDescription></Alert>}
      {acc.status === 'ok' && cfg && (
        <>
          <div className="grid gap-4 lg:grid-cols-2">
            <Headline title="Live record" blurb="Predictions frozen before tipoff, with the lock time stored." origin={acc.data.live} tol={f.tol} minClaim={MIN_CLAIM} />
            <Headline title="Backfilled record (backtest)" blurb="Walk-forward replay, same models, no peeking. Not a live record." origin={acc.data.backfilled} tol={f.tol} minClaim={MIN_CLAIM} />
          </div>
          <FilterBar f={f} set={(n) => setSearch(filtersToSearch(n))} entities={entities} intervalLevel={cfg.interval_level} pctText={pctText} />
          <Explorer f={f} cfg={cfg} entities={entities} minClaim={MIN_CLAIM} />
        </>
      )}
      <MethodsPanel />
    </div>
  )
}
