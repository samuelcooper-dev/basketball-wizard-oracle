import { Badge } from '@/components/ui/8bit/badge'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/8bit/table'
import type { PlayerPred, Team } from '@/lib/data'
import { num } from '@/lib/format'
import { Headshot } from './Headshot'

const MODEL = 'statistical'

function Cell({ line, dnp }: { line?: [number, number, number]; dnp: boolean }) {
  if (!line) return <TableCell className="px-1 text-right text-dim">n/a</TableCell>
  return (
    <TableCell className={`px-1 text-right tabular-nums ${dnp ? 'text-dim line-through' : ''}`}>
      <span className="block font-semibold">{num(line[0])}</span>
      <span className="block text-xs text-dim">{num(line[1])} to {num(line[2])}</span>
    </TableCell>
  )
}

export function PlayerLines({ team, players, dnp, gameId }: { team: Team; players: PlayerPred[]; dnp: Set<string> | null; gameId: string }) {
  const rows = players.filter((p) => p.team_id === team.id && p.p[MODEL]).sort((a, b) => (b.p[MODEL].pts?.[0] ?? 0) - (a.p[MODEL].pts?.[0] ?? 0))
  if (!rows.length) return <p className="text-sm text-dim">No player lines for {team.abbr}.</p>
  return (
    <Table aria-label={`${team.name} predicted lines`}>
      <TableHeader>
        <TableRow>
          <TableHead className="px-1">{team.abbr}</TableHead>
          <TableHead className="px-1 text-right">PTS</TableHead>
          <TableHead className="px-1 text-right">REB</TableHead>
          <TableHead className="px-1 text-right">AST</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {rows.map((p) => {
          const isDnp = dnp?.has(`${gameId}|${p.player_id}`) ?? false
          return (
            <TableRow key={p.player_id}>
              <TableCell>
                <div className="flex items-center gap-2">
                  <Headshot id={p.player_id} name={p.name} />
                  <div className="min-w-0 max-w-20 sm:max-w-none">
                    <p className="truncate text-xs font-medium sm:text-sm">{p.name}</p>
                    <div className="flex flex-wrap gap-1">
                      {p.inj && <Badge font="normal" variant={p.inj === 'out' ? 'destructive' : 'secondary'}>{p.inj === 'out' ? 'Out' : 'Day-to-day'}</Badge>}
                      {isDnp && <Badge font="normal" variant="secondary">DNP, voided</Badge>}
                    </div>
                  </div>
                </div>
              </TableCell>
              <Cell line={p.p[MODEL].pts} dnp={isDnp} />
              <Cell line={p.p[MODEL].reb} dnp={isDnp} />
              <Cell line={p.p[MODEL].ast} dnp={isDnp} />
            </TableRow>
          )
        })}
      </TableBody>
    </Table>
  )
}
