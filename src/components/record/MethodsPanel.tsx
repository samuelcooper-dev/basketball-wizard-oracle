import { Alert, AlertDescription, AlertTitle } from '@/components/ui/8bit/alert'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/8bit/card'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import { useAsync } from '@/hooks/useAsync'
import { getLimitationsFull, getVersus, MODEL_SHORT, type MetricSummary } from '@/lib/data'

const SHOW = ['dnp', 'after_lock', 'no_lineups', 'within_noise', 'backfilled', 'calibration']

const fmt = (x: number | undefined, d = 4) => (x === undefined ? 'n/a' : x.toFixed(d))

/** The Elo sentence is built from versus.json, so the numbers and the label can never drift from the data. */
function eloSentence(m: MetricSummary | undefined, n: number): string | null {
  if (!m) return null
  const v = m.values
  const parts = Object.keys(v).map((k) => `${MODEL_SHORT[k] ?? k} ${fmt(v[k])}`).join(', ')
  const gaps = Object.entries(m.vs_baseline ?? {})
    .map(([k, g]) => (g.diff === null || g.se === null ? null : `${MODEL_SHORT[k] ?? k} ${g.diff > 0 ? 'ahead of' : 'behind'} the baseline by ${Math.abs(g.diff).toFixed(4)} (paired SE ${g.se.toFixed(4)})`))
    .filter(Boolean)
    .join('; ')
  return `On ${n} backtest games the game Brier scores are ${parts}. ${gaps}. Label: ${m.label ?? 'unlabelled'}. The simple Elo baseline is not clearly beaten.`
}

/** Methods and limitations. Text and numbers come from limitations.json and versus.json. */
export default function MethodsPanel() {
  const lim = useAsync(getLimitationsFull, [])
  const ver = useAsync(getVersus, [])
  return (
    <Card font="normal" className="min-w-0" aria-labelledby="methods-h">
      <CardHeader font="normal" className="min-w-0">
        <CardTitle><h2 id="methods-h" className="font-heading text-sm text-gold">Methods and limitations</h2></CardTitle>
      </CardHeader>
      <CardContent font="normal" className="min-w-0 space-y-3 text-sm">
        {lim.status === 'loading' && <Skeleton className="h-24 w-full" />}
        {lim.status === 'error' && <Alert variant="destructive"><AlertTitle>Could not load limitations</AlertTitle><AlertDescription>See the README, section Known limitations.</AlertDescription></Alert>}
        {lim.status === 'ok' && (
          <>
            <p className="text-dim">
              Backtest of {String(lim.data.size.backtest_games)} games and {String(lim.data.size.backtest_player_lines_per_stat)} player lines per stat
              ({String(lim.data.size.backtest_from)} to {String(lim.data.size.backtest_to)}). Live record: {String(lim.data.size.live_games)} games, {String(lim.data.size.live_player_lines)} player lines.
              No winner is named under {String(lim.data.size.min_graded_for_claim)} graded predictions.
            </p>
            <ul className="space-y-2">
              {SHOW.map((id) => lim.data.items.find((i) => i.id === id)).filter((i) => !!i).map((i) => (
                <li key={i.id}><span className="font-semibold">{i.title}.</span> <span className="text-dim">{i.text}</span></li>
              ))}
              {ver.status === 'ok' && eloSentence(ver.data.backfilled.summary?.metrics.game_brier, ver.data.backfilled.n_games) && (
                <li><span className="font-semibold">Elo wins games within noise.</span> <span className="text-dim">{eloSentence(ver.data.backfilled.summary?.metrics.game_brier, ver.data.backfilled.n_games)}</span></li>
              )}
            </ul>
            <p className="text-xs text-dim">Limitations file generated {lim.data.generated_at}. All limitations are in the README.</p>
          </>
        )}
      </CardContent>
    </Card>
  )
}
