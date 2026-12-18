import { Badge } from '@/components/ui/8bit/badge'
import { Card, CardContent } from '@/components/ui/8bit/card'
import { localTime } from '@/lib/format'
import type { BoardTeam } from '@/lib/live'
import { periodLabel } from '@/lib/plays'

interface Props {
  home: BoardTeam; away: BoardTeam
  state: string; detail: string; period: number; clock: string; start?: string
  pHome: number | null; pHomeNote?: string
}

function Side({ team, lead, trail, align }: { team: BoardTeam; lead: boolean; trail: boolean; align: 'left' | 'right' }) {
  return (
    <div className={`flex min-w-0 flex-1 flex-col gap-1 ${align === 'right' ? 'items-end text-right' : 'items-start'}`}>
      {team.logo && <img src={team.logo} alt="" width={48} height={48} className="size-10 object-contain sm:size-12" />}
      <p className="font-heading text-xs sm:text-sm">{team.abbr}</p>
      <p className={`font-heading text-2xl tabular-nums sm:text-4xl ${lead ? 'text-gold' : trail ? 'text-dim' : 'text-foreground'}`} aria-label={`${team.name} ${team.score}`}>{team.score}</p>
      <p className="h-4 text-xs">{lead ? <span className="font-semibold text-gold">Leading</span> : trail ? <span className="text-dim">Trailing</span> : ''}</p>
    </div>
  )
}

export function statusText(state: string, detail: string, period: number, clock: string, start?: string): { label: string; live: boolean } {
  if (state === 'in') {
    if (/half/i.test(detail)) return { label: 'Halftime', live: true }
    return { label: `${periodLabel(period)} ${clock}`.trim(), live: true }
  }
  if (state === 'post') return { label: detail || 'Final', live: false }
  return { label: start ? `Tips ${localTime(start)}` : 'Scheduled', live: false }
}

export default function Scoreboard({ home, away, state, detail, period, clock, start, pHome, pHomeNote }: Props) {
  const started = state !== 'pre'
  const diff = home.score - away.score
  const s = statusText(state, detail, period, clock, start)
  return (
    <Card font="normal" role="group" aria-label={`${away.abbr} at ${home.abbr} scoreboard`}>
      <CardContent className="space-y-3 px-3 py-4 sm:px-6">
        <div className="flex items-center justify-center gap-2">
          {s.live && <Badge font="normal" variant="destructive">LIVE</Badge>}
          <p className="font-heading text-xs sm:text-sm" aria-live="polite">{s.label}</p>
        </div>
        <div className="flex items-start gap-2">
          <Side team={away} lead={started && diff < 0} trail={started && diff > 0} align="left" />
          <span className="pt-14 font-heading text-xs text-dim">@</span>
          <Side team={home} lead={started && diff > 0} trail={started && diff < 0} align="right" />
        </div>
        {started && diff === 0 && <p className="text-center text-xs text-dim">Tied</p>}
        {pHome !== null && (
          <p className="text-center text-sm">
            <span className="text-dim">Win probability: </span>
            <span className="font-semibold">{away.abbr} {Math.round((1 - pHome) * 100)}%</span>
            <span className="text-dim"> / </span>
            <span className="font-semibold">{home.abbr} {Math.round(pHome * 100)}%</span>
            {pHomeNote && <span className="block text-xs text-dim">{pHomeNote}</span>}
          </p>
        )}
      </CardContent>
    </Card>
  )
}
