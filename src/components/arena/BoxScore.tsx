import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/8bit/table'
import type { BoardTeam, BoxPlayer } from '@/lib/live'

const COLS = ['MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'TO', 'PF', 'FG', '3PT', 'FT', '+/-'] as const

function Team({ team, players }: { team: BoardTeam; players: BoxPlayer[] }) {
  const played = players.filter((p) => !p.dnp)
  const out = players.filter((p) => p.dnp)
  if (!players.length) return <p className="text-sm text-dim">No box score for {team.abbr} yet.</p>
  return (
    <Table aria-label={`${team.name} box score`}>
      <TableHeader>
        <TableRow>
          <TableHead className="px-1">{team.abbr}</TableHead>
          {COLS.map((c) => <TableHead key={c} className="px-1 text-right">{c}</TableHead>)}
        </TableRow>
      </TableHeader>
      <TableBody>
        {played.map((p) => (
          <TableRow key={p.id}>
            <TableCell className="whitespace-nowrap px-1 text-xs font-medium sm:text-sm">{p.name}<span className="ml-1 text-xs text-dim">{p.pos}</span></TableCell>
            {COLS.map((c) => <TableCell key={c} className="px-1 text-right text-xs tabular-nums sm:text-sm">{p.stats[c] ?? '-'}</TableCell>)}
          </TableRow>
        ))}
        {out.length > 0 && (
          <TableRow><TableCell colSpan={COLS.length + 1} className="px-1 text-xs text-dim">Did not play: {out.map((p) => p.name).join(', ')}</TableCell></TableRow>
        )}
      </TableBody>
    </Table>
  )
}

export default function BoxScore({ home, away, box }: { home: BoardTeam; away: BoardTeam; box: { home: BoxPlayer[]; away: BoxPlayer[] } }) {
  return (
    <div className="space-y-4">
      <div className="grid items-start gap-4 xl:grid-cols-2">
        <Team team={away} players={box.away} />
        <Team team={home} players={box.home} />
      </div>
      <p className="text-xs text-dim">Live from the same feed as the log. Minutes and +/- are ESPN's, rounded to the minute.</p>
    </div>
  )
}
