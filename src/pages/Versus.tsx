import { lazy, useMemo, useState } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/8bit/alert'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/8bit/card'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/8bit/table'
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/8bit/toggle-group'
import LazyChart from '@/components/record/LazyChart'
import { LearningTable, type LcMetric } from '@/components/record/LearningTable'
import MethodsPanel from '@/components/record/MethodsPanel'
import PageNav from '@/components/record/PageNav'
import { MIN_WINDOW_GAMES, noiseSummary } from '@/components/record/bandsLib'
import { useAsync } from '@/hooks/useAsync'
import { getCalibration, getLearningCurve, getLimitationsFull, getVersus, MODELS, MODEL_SHORT, type Versus, type VersusOrigin } from '@/lib/data'
import { useQueryState } from '@/lib/record'

const ValueChart = lazy(() => import('@/components/record/charts').then((m) => ({ default: m.ValueChart })))
const GapChart = lazy(() => import('@/components/record/charts').then((m) => ({ default: m.GapChart })))
const LearningChart = lazy(() => import('@/components/record/charts').then((m) => ({ default: m.LearningChart })))
const CalibrationChart = lazy(() => import('@/components/record/charts').then((m) => ({ default: m.CalibrationChart })))

type Origin = 'live' | 'backfilled'
const METRIC_LABEL: Record<string, string> = {
  game_brier: 'Game Brier', game_log_loss: 'Game log loss', margin_mae: 'Margin MAE', pts_mae: 'Points MAE', reb_mae: 'Rebounds MAE', ast_mae: 'Assists MAE',
}
const ROLL: { id: string; label: string }[] = [
  { id: 'pts_mae', label: 'Points' }, { id: 'reb_mae', label: 'Rebounds' }, { id: 'ast_mae', label: 'Assists' }, { id: 'brier', label: 'Game Brier' },
]

function Ahead({ o, min }: { o: VersusOrigin; min: number }) {
  const m = o.summary?.metrics
  if (!m) return <p className="text-sm text-dim">No graded rows yet.</p>
  return (
    <div className="overflow-x-auto">
      <Table font="normal" aria-label="Who is ahead, per metric">
        <TableHeader>
          <TableRow>
            <TableHead className="px-1">Metric (lower is better)</TableHead>
            <TableHead className="px-1 text-right">n</TableHead>
            {MODELS.map((id) => <TableHead key={id} className="px-1 text-right">{MODEL_SHORT[id]}</TableHead>)}
            <TableHead className="px-1">Verdict</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {Object.entries(METRIC_LABEL).map(([k, label]) => {
            const x = m[k]
            if (!x) return null
            const verdict = x.n < min ? `too early (n under ${min})` : x.label === 'leading' ? `${MODEL_SHORT[x.leader ?? ''] ?? x.leader} leading` : 'within noise'
            return (
              <TableRow key={k}>
                <TableCell className="px-1">{label}</TableCell>
                <TableCell className="px-1 text-right tabular-nums">{x.n.toLocaleString()}</TableCell>
                {MODELS.map((id) => <TableCell key={id} className="px-1 text-right tabular-nums">{x.values[id]?.toFixed(k.includes('mae') ? 3 : 4)}</TableCell>)}
                <TableCell className={`px-1 ${verdict.endsWith('leading') ? 'font-semibold text-gold' : 'text-dim'}`}>{verdict}</TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}

function Rolling({ v, origin }: { v: Versus; origin: Origin }) {
  const [metric, setMetric] = useState('pts_mae')
  const o = v[origin]
  const bands = o.bands
  const drawn = bands ? (bands.n_games[metric] ?? []).filter((n) => n >= 2).length : 0
  const label = ROLL.find((r) => r.id === metric)?.label
  return (
    <Card font="normal" className="min-w-0" aria-label="Rolling error over time">
      <CardHeader font="normal" className="min-w-0">
        <CardTitle><h2 className="font-heading text-xs text-gold">Rolling error over time</h2></CardTitle>
        <p className="text-xs text-dim">
          {bands ? `Each point is the last ${bands.bootstrap.window_dates} game dates. Shaded bands are 95% intervals from a game-clustered bootstrap (${bands.bootstrap.resamples.toLocaleString()} resamples of whole games). Windows under ${MIN_WINDOW_GAMES} games are not drawn. Lower is better.` : ''}
        </p>
      </CardHeader>
      <CardContent font="normal" className="min-w-0 space-y-4">
        <ToggleGroup type="single" value={metric} onValueChange={(x) => x && setMetric(x)} aria-label="Metric" className="flex-wrap gap-2" font="normal" variant="outline">
          {ROLL.map((r) => <ToggleGroupItem key={r.id} value={r.id} font="normal" className="px-2">{r.label}</ToggleGroupItem>)}
        </ToggleGroup>
        {!bands || drawn < 2 ? (
          <p className="text-sm text-dim" role="status">Not enough graded dates in the {origin} record to draw a line ({o.n_games} games). The backfilled replay has the history.</p>
        ) : (
          <>
            <h3 className="font-heading text-xs text-purple-light">{label}: each model</h3>
            <LazyChart height="h-72"><ValueChart bands={bands} metric={metric} /></LazyChart>
            <h3 className="font-heading text-xs text-purple-light">{label}: gap to the baseline (below the line is better)</h3>
            <LazyChart height="h-64"><GapChart bands={bands} metric={metric} /></LazyChart>
            <ul className="space-y-1 text-sm">
              {['statistical', 'mlp'].map((id) => {
                const s = noiseSummary(bands, metric, id)
                return (
                  <li key={id}>
                    <span className="font-semibold">{MODEL_SHORT[id]}:</span>{' '}
                    {s.total === 0 ? 'no windows to compare.' : s.clear === 0 ? <>within noise in all {s.total} windows (the band always includes 0).</> : <>clear of the baseline in {s.clear} of {s.total} windows ({s.better} better, {s.clear - s.better} worse); within noise in the other {s.total - s.clear}.</>}
                  </li>
                )
              })}
            </ul>
            <p className="text-xs text-dim">{`Overlapping windows are not independent, so a run of clear windows is one finding seen many times. Windows under ${MIN_WINDOW_GAMES} games are left out because their bands are too wide to read.`}</p>
          </>
        )}
      </CardContent>
    </Card>
  )
}

export default function VersusPage() {
  const [search, setSearch] = useQueryState()
  const origin: Origin = new URLSearchParams(search).get('origin') === 'live' ? 'live' : 'backfilled'
  const ver = useAsync(getVersus, [])
  const lc = useAsync(getLearningCurve, [])
  const cal = useAsync(getCalibration, [])
  const lim = useAsync(getLimitationsFull, [])
  const [lcm, setLcm] = useState<LcMetric>('brier')
  const calItem = useMemo(() => (lim.status === 'ok' ? lim.data.items.find((i) => i.id === 'calibration') : undefined), [lim])
  return (
    <div className="space-y-4">
      <header className="space-y-2">
        <h1 className="font-heading text-base text-gold">Versus over time</h1>
        <p className="max-w-3xl text-sm text-dim">The three contenders on the same games and the same player lines. A gap is only a finding when its band clears zero.</p>
        <PageNav current="versus" />
        <ToggleGroup type="single" value={origin} onValueChange={(x) => x && setSearch(x === 'live' ? '?origin=live' : '')} aria-label="Record" className="flex-wrap gap-2" font="normal" variant="outline">
          <ToggleGroupItem value="backfilled" font="normal" className="px-2">Backfilled backtest</ToggleGroupItem>
          <ToggleGroupItem value="live" font="normal" className="px-2">Live</ToggleGroupItem>
        </ToggleGroup>
      </header>

      {ver.status === 'loading' && <Skeleton className="h-[1400px] w-full" />}
      {ver.status === 'error' && <Alert variant="destructive"><AlertTitle>Versus data is unavailable</AlertTitle><AlertDescription>versus.json could not be loaded ({ver.error}).</AlertDescription></Alert>}
      {ver.status === 'ok' && (
        <>
          <Card font="normal" className="min-w-0" aria-label="Who is ahead">
            <CardHeader font="normal" className="min-w-0">
              <CardTitle className="flex flex-wrap items-center gap-2">
                <h2 className="font-heading text-xs text-gold">Who is ahead</h2>
                <span className="font-sans text-xs font-normal text-dim">{origin === 'live' ? 'Live' : 'Backfilled'}: {ver.data[origin].n_games} games, {ver.data[origin].n_player_lines.toLocaleString()} lines per stat</span>
              </CardTitle>
              <p className="text-xs text-dim">
                {origin === 'backfilled' ? 'A replay on past games, not a live record. ' : ''}A leader is named only with at least {ver.data.min_graded_for_claim} graded predictions and a paired gap over twice its standard error. The player-line standard errors treat lines as independent, so they are probably too small.
              </p>
            </CardHeader>
            <CardContent font="normal" className="min-w-0"><Ahead o={ver.data[origin]} min={ver.data.min_graded_for_claim} /></CardContent>
          </Card>

          <Rolling v={ver.data} origin={origin} />
        </>
      )}

      <Card font="normal" className="min-w-0" aria-label="Learning curve">
        <CardHeader font="normal" className="min-w-0">
          <CardTitle><h2 className="font-heading text-xs text-gold">Learning curve</h2></CardTitle>
          {lc.status === 'ok' && <p className="text-xs text-dim">Error on one fixed test set ({lc.data.test.from} to {lc.data.test.to}, {lc.data.test.n_games} games, {lc.data.test.n_player_rows.toLocaleString()} player lines) against how much history the models trained on. {lc.data.note}</p>}
        </CardHeader>
        <CardContent font="normal" className="min-w-0 space-y-3">
          {lc.status === 'loading' && <Skeleton className="h-64 w-full" />}
          {lc.status === 'error' && <p className="text-sm text-dim">The learning curve file could not be loaded.</p>}
          {lc.status === 'ok' && (
            <>
              <ToggleGroup type="single" value={lcm} onValueChange={(x) => x && setLcm(x as LcMetric)} aria-label="Learning curve metric" className="flex-wrap gap-2" font="normal" variant="outline">
                <ToggleGroupItem value="brier" font="normal" className="px-2">Game Brier</ToggleGroupItem>
                <ToggleGroupItem value="pts" font="normal" className="px-2">Points MAE</ToggleGroupItem>
                <ToggleGroupItem value="reb" font="normal" className="px-2">Rebounds MAE</ToggleGroupItem>
                <ToggleGroupItem value="ast" font="normal" className="px-2">Assists MAE</ToggleGroupItem>
              </ToggleGroup>
              <LazyChart height="h-64"><LearningChart lc={lc.data} metric={lcm} /></LazyChart>
              <LearningTable lc={lc.data} metric={lcm} />
              <p className="text-xs text-dim">The gap column is model minus baseline with its paired standard error; inside two standard errors it is labelled within noise. Only about eight months of history exist, so the last point is all of it. Player standard errors treat lines as independent.</p>
            </>
          )}
        </CardContent>
      </Card>

      <Card font="normal" className="min-w-0" aria-label="Calibration">
        <CardHeader font="normal" className="min-w-0">
          <CardTitle><h2 className="font-heading text-xs text-gold">Calibration</h2></CardTitle>
          {cal.status === 'ok' && <p className="text-xs text-dim">If a model says 80%, the picked side should win about 80% of the time, which is the dashed diagonal. The red band marks 70 to 90% stated confidence. Backtest from {cal.data.window_from}, {cal.data.method} scaling fitted walk-forward on earlier games only.</p>}
        </CardHeader>
        <CardContent font="normal" className="min-w-0 space-y-3">
          {cal.status === 'loading' && <Skeleton className="h-56 w-full" />}
          {cal.status === 'error' && <p className="text-sm text-dim">The calibration file could not be loaded.</p>}
          {cal.status === 'ok' && <div className="grid gap-4 lg:grid-cols-3">{MODELS.map((m) => <LazyChart key={m} height="h-80"><CalibrationChart cal={cal.data} model={m} /></LazyChart>)}</div>}
          {calItem && <p className="text-sm"><span className="font-semibold">{calItem.title}.</span> <span className="text-dim">{calItem.text}</span></p>}
        </CardContent>
      </Card>

      <MethodsPanel />
    </div>
  )
}
