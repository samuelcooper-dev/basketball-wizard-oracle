import { useState } from 'react'
import { Badge } from '@/components/ui/8bit/badge'
import { Button } from '@/components/ui/8bit/button'
import { Card, CardContent, CardHeader } from '@/components/ui/8bit/card'
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from '@/components/ui/8bit/collapsible'
import { Progress } from '@/components/ui/8bit/progress'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import { getDnp, type GamePred, type ScheduleGame } from '@/lib/data'
import { useAsync } from '@/hooks/useAsync'
import { clock, localTime, pct } from '@/lib/format'
import { PlayerLines } from './PlayerLines'

const HEADLINE = 'statistical'
const LABEL: Record<string, string> = { statistical: 'Statistical model', mlp: 'Neural network (MLP)', baseline: 'Elo baseline' }

function Side({ team, align }: { team: ScheduleGame['home']; align: 'left' | 'right' }) {
  return (
    <div className={`flex min-w-0 flex-1 items-center gap-2 ${align === 'right' ? 'flex-row-reverse text-right' : ''}`}>
      {team.logo && <img src={team.logo} alt="" loading="lazy" width={36} height={36} className="size-9 shrink-0 object-contain" />}
      <div className="min-w-0">
        <p className="truncate font-heading text-xs">{team.abbr}</p>
        <p className="truncate text-xs text-dim">{team.name}</p>
      </div>
    </div>
  )
}

function LockLabel({ pred }: { pred: GamePred | undefined }) {
  if (!pred) return <Badge font="normal" variant="secondary">Awaiting lock</Badge>
  if (pred.lock_at) return <Badge font="normal" variant="default">Locked at {clock(pred.lock_at)}</Badge>
  return <Badge font="normal" variant="secondary">Preliminary, not yet locked</Badge>
}

export default function GameCard({ game, pred }: { game: ScheduleGame; pred: GamePred | undefined }) {
  const [open, setOpen] = useState(false)
  const h = pred?.game[HEADLINE]
  const final = game.state === 'post'
  const dnp = useAsync(open && final && pred ? () => getDnp(game.date) : null, [open, final, game.date, !!pred])
  const pHome = h?.home_win_prob
  const pick = pHome === undefined ? null : pHome >= 0.5 ? { team: game.home, p: pHome } : { team: game.away, p: 1 - pHome }
  return (
    <Card font="normal" role="group" aria-label={`${game.away.abbr} at ${game.home.abbr}`}>
      <CardHeader font="normal" className="gap-3 px-3 sm:px-6">
        <div className="flex items-center gap-2">
          <Side team={game.away} align="left" />
          <span className="font-heading text-xs text-dim">@</span>
          <Side team={game.home} align="right" />
        </div>
        <div className="flex flex-col gap-1 text-xs sm:flex-row sm:items-center sm:justify-between">
          <span className="text-dim">{final ? `Final ${game.away.score ?? '?'} to ${game.home.score ?? '?'}` : game.state === 'in' ? `Live: ${game.status}` : localTime(game.tipoff_utc)}</span>
          <LockLabel pred={pred} />
        </div>
      </CardHeader>
      <CardContent className="space-y-3 px-3 sm:px-6">
        {pick && pHome !== undefined ? (
          <div>
            <p className="mb-2 text-sm"><span className="font-semibold text-gold">{pick.team.abbr}</span> favoured at <span className="font-heading text-xs">{pct(pick.p)}</span> <span className="text-dim">({LABEL[HEADLINE]})</span></p>
            <Progress value={Math.round(pHome * 100)} variant="retro" aria-label={`${game.home.abbr} win probability ${pct(pHome)}`} />
            <div className="mt-2 flex justify-between text-xs text-dim"><span>{game.away.abbr} {pct(1 - pHome)}</span><span>{game.home.abbr} {pct(pHome)}</span></div>
          </div>
        ) : (
          <p className="text-sm text-dim">{final ? 'No prophecy was recorded for this game.' : 'The Oracle speaks about 90 to 120 minutes before tipoff.'}</p>
        )}
        {pred && (
          <Collapsible open={open} onOpenChange={setOpen}>
            <CollapsibleTrigger asChild><Button type="button" variant="outline" font="normal" size="sm" className="w-full font-sans!">{open ? 'Hide details' : 'Details and player lines'}</Button></CollapsibleTrigger>
            <CollapsibleContent className="mt-3 space-y-4 [&_*]:font-sans!">
              <section aria-label="Models side by side">
                <ul className="space-y-1 text-sm">
                  {Object.entries(pred.game).sort(([a]) => (a === HEADLINE ? -1 : 0)).map(([m, g]) => (
                    <li key={m} className="flex justify-between gap-2"><span>{LABEL[m] ?? m}</span>
                      <span className="tabular-nums text-dim">{game.home.abbr} {pct(g.home_win_prob)}, margin {g.pred_margin >= 0 ? '+' : ''}{g.pred_margin.toFixed(1)}{g.home_win_prob_raw !== undefined ? ` (raw ${pct(g.home_win_prob_raw)})` : ''}</span></li>
                  ))}
                </ul>
                <p className="mt-1 text-xs text-dim">Margin is home minus away. The three models see the same inputs. A gap between them is not a claim that one is better.</p>
              </section>
              {final && dnp.status === 'loading' && <Skeleton className="h-4 w-40" />}
              {final && dnp.status === 'error' && <p className="text-xs text-dim">DNP information is unavailable, so voided lines are not marked.</p>}
              {[game.away, game.home].map((t) => (
                <PlayerLines key={t.id} team={t} players={pred.players} gameId={game.id} dnp={dnp.status === 'ok' ? dnp.data : null} />
              ))}
              <p className="text-xs text-dim">Intervals are the model's own 80% range, so about one line in five should fall outside. Predictions are frozen at the lock, so late scratches are invisible.</p>
            </CollapsibleContent>
          </Collapsible>
        )}
      </CardContent>
    </Card>
  )
}
