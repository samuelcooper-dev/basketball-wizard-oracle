import { useMemo } from 'react'
import { Badge } from '@/components/ui/8bit/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/8bit/table'
import type { GamePred } from '@/lib/data'
import { num } from '@/lib/format'
import type { BoardTeam, BoxPlayer } from '@/lib/live'
import { project, PSEUDO_MIN, type ProjectionOut } from '@/lib/projection'

const MODEL = 'statistical'
const STATS = [['pts', 'PTS', 'PTS'], ['reb', 'REB', 'REB'], ['ast', 'AST', 'AST']] as const

interface Row { id: number; name: string; min: number; out: Record<'pts' | 'reb' | 'ast', ProjectionOut> }

function rows(box: BoxPlayer[], pre: GamePred, teamId: number, gameMinLeft: number): Row[] {
  const preById = new Map(pre.players.filter((p) => p.team_id === teamId).map((p) => [p.player_id, p]))
  const res: Row[] = []
  for (const b of box) {
    const pp = preById.get(b.id)
    const m = pp?.p[MODEL]
    if (!pp || !m || !pp.min_l10 || b.dnp) continue
    const minPlayed = parseFloat(b.stats.MIN) || 0
    const out = {} as Row['out']
    let ok = true
    for (const [k, label] of STATS) {
      const line = m[k]
      if (!line) { ok = false; break }
      out[k] = project({ pred: line[0], lo: line[1], hi: line[2], predMin: pp.min_l10, sofar: parseFloat(b.stats[label]) || 0, minPlayed, gameMinLeft })
    }
    if (ok) res.push({ id: b.id, name: b.name, min: minPlayed, out })
  }
  return res.sort((a, b) => b.out.pts.pace - a.out.pts.pace)
}

function Team({ team, list, final }: { team: BoardTeam; list: Row[]; final: boolean }) {
  if (!list.length) return <p className="text-sm text-dim">No projections for {team.abbr}: no pre-game lines matched the box score.</p>
  return (
    <Table aria-label={`${team.name} live projections`}>
      <TableHeader>
        <TableRow>
          <TableHead className="px-1">{team.abbr}</TableHead>
          {STATS.map(([, , l]) => <TableHead key={l} className="px-1 text-right">{l}</TableHead>)}
        </TableRow>
      </TableHeader>
      <TableBody>
        {list.map((r) => (
          <TableRow key={r.id}>
            <TableCell className="whitespace-nowrap px-1 text-xs font-medium sm:text-sm">{r.name}<span className="block text-xs text-dim">{num(r.min)} min</span></TableCell>
            {STATS.map(([k]) => {
              const o = r.out[k]
              return (
                <TableCell key={k} className="px-1 text-right tabular-nums">
                  <span className="block text-sm font-semibold">{final ? num(o.sofar) : `~${o.pace.toFixed(1)}`}</span>
                  <span className="block text-xs text-dim">{final ? 'final' : `now ${num(o.sofar)}`}</span>
                  <span className="block whitespace-nowrap text-xs text-dim">pre {num(o.pred)} ({num(o.lo)} to {num(o.hi)})</span>
                </TableCell>
              )
            })}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

export default function Projections({ pre, home, away, box, state, gameMinLeft }: {
  pre: GamePred | null; home: BoardTeam; away: BoardTeam; box: { home: BoxPlayer[]; away: BoxPlayer[] }; state: string; gameMinLeft: number
}) {
  const final = state === 'post'
  const left = final ? 0 : gameMinLeft
  const h = useMemo(() => (pre ? rows(box.home, pre, home.id, left) : []), [pre, box.home, home.id, left])
  const a = useMemo(() => (pre ? rows(box.away, pre, away.id, left) : []), [pre, box.away, away.id, left])
  if (state === 'pre') return <p className="text-sm text-dim">Projections start at tipoff.</p>
  if (!pre) return <p className="text-sm text-dim">No pre-game prophecy was recorded for this game, so there is nothing to project from.</p>
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-2"><Badge font="normal" variant="secondary">Heuristic</Badge>
        <p className="text-xs text-dim">{final ? 'Final: the line they finished with against the pre-game line.' : '"~" is a pace estimate: predicted X, on pace for Y.'}</p></div>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        <Team team={away} list={a} final={final} />
        <Team team={home} list={h} final={final} />
      </div>
      <p className="text-xs text-dim">
        This is a rule of thumb, not a trained model, and it has not been evaluated. The pace blends the pre-game prediction with the player's rate so far, counting the pre-game rate as {PSEUDO_MIN} minutes of play, then adds that rate for the minutes still expected.
        Expected minutes are the player's last-10 average, because the stored pre-game record has no minutes forecast, and are capped by the game clock. The interval shown is the pre-game 80% interval and does not move. Blowouts, foul trouble and injuries are not modelled.
      </p>
    </div>
  )
}
