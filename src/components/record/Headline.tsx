import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/8bit/card'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/8bit/table'
import { MODEL_SHORT, MODELS, type AccModel, type AccWinLoss } from '@/lib/data'
import type { Mode } from '@/lib/grading'

const rate = (r?: AccWinLoss) => (r && r.rate !== null ? `${(r.rate * 100).toFixed(1)}%` : 'n/a')
const wl = (r?: AccWinLoss) => (r ? `${r.wins}W ${r.losses}L` : 'no data')

function playerRec(m: AccModel | undefined, stat: string, tol: Mode): AccWinLoss | undefined {
  const s = m?.players?.[stat]
  if (!s) return undefined
  return s.headline_mode === tol ? s.headline : s.secondary_mode === tol ? s.secondary : undefined
}

interface Props { title: string; blurb: string; origin: { rows: number; from?: string | null; to?: string | null; models: Record<string, AccModel> }; tol: Mode; minClaim: number }

/** One record per model from accuracy.json. Live and backfilled are two separate cards and are never summed. */
export default function Headline({ title, blurb, origin, tol, minClaim }: Props) {
  const games = (id: string) => origin.models[id]?.games?.record
  const nGames = Math.max(0, ...MODELS.map((id) => { const r = games(id); return r ? r.wins + r.losses : 0 }))
  const dnp = origin.models.statistical?.dnp_player_games
  return (
    <Card font="normal" className="min-w-0" aria-label={title}>
      <CardHeader font="normal" className="min-w-0">
        <CardTitle className="flex flex-wrap items-center gap-2">
          <h2 className="font-heading text-xs text-gold">{title}</h2>
          <span className="font-sans text-xs font-normal text-dim">{origin.from ?? 'no data'} to {origin.to ?? ''}</span>
        </CardTitle>
        <p className="text-xs text-dim">{blurb}</p>
      </CardHeader>
      <CardContent font="normal" className="min-w-0 space-y-2">
        <div className="overflow-x-auto">
          <Table font="normal" aria-label={`${title}: record per model`}>
            <TableHeader>
              <TableRow>
                <TableHead className="px-1">Model</TableHead>
                <TableHead className="px-1 text-right">Game picks</TableHead>
                <TableHead className="px-1 text-right">PTS</TableHead>
                <TableHead className="px-1 text-right">REB</TableHead>
                <TableHead className="px-1 text-right">AST</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {MODELS.map((id) => (
                <TableRow key={id}>
                  <TableCell className="px-1 font-semibold">{MODEL_SHORT[id]}</TableCell>
                  {[games(id), playerRec(origin.models[id], 'pts', tol), playerRec(origin.models[id], 'reb', tol), playerRec(origin.models[id], 'ast', tol)].map((r, i) => (
                    <TableCell key={i} className="px-1 text-right tabular-nums">
                      <span className="block font-semibold">{rate(r)}</span>
                      <span className="block text-xs text-dim">{wl(r)}</span>
                    </TableCell>
                  ))}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
        <p className="text-xs text-dim">
          {nGames} graded games. DNP player-games voided: {dnp ?? 0} (not counted as wins or losses).{' '}
          {nGames < minClaim ? `Under ${minClaim} graded predictions, so no winner is named.` : 'No winner is named from a win rate; see Versus for error comparisons.'}
          {tol === 'interval' ? ' In interval mode a player win means the actual landed inside the 80% interval, so the rate should sit near 80% by design: it tests calibration and is not a skill score.' : ' Percent mode counts a win when the actual is within the tolerance in config/tolerances.json.'}
        </p>
      </CardContent>
    </Card>
  )
}
