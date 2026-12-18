import { useMemo } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/8bit/card'
import type { LiveEval } from '@/lib/data'
import type { Play } from '@/lib/plays'
import { gameTime, liveProb, REG_MIN } from '@/lib/winprob'

export function useWinSeries(plays: Play[], pPre: number, sigma: number | null) {
  return useMemo(() => {
    if (sigma === null) return []
    const pts: { x: number; p: number }[] = [{ x: 0, p: pPre }]
    let lastKey = ''
    for (const pl of plays) {
      const g = gameTime(pl.p, pl.c)
      const key = `${pl.hs}-${pl.as}-${Math.floor(g.elapsed)}`
      if (key === lastKey) continue
      lastKey = key
      pts.push({ x: g.elapsed, p: liveProb(pl.hs - pl.as, pl.p, pl.c, pPre, sigma).p })
    }
    return pts
  }, [plays, pPre, sigma])
}

export default function WinProbChart({ series, home, away, ev, hasPre }: { series: { x: number; p: number }[]; home: string; away: string; ev: LiveEval | null; hasPre: boolean }) {
  const xmax = Math.max(REG_MIN, ...series.map((s) => s.x))
  const d = series.map((s, i) => `${i ? 'L' : 'M'}${((s.x / xmax) * 100).toFixed(2)},${((1 - s.p) * 40).toFixed(2)}`).join(' ')
  const last = series[series.length - 1]
  return (
    <Card font="normal">
      <CardHeader font="normal" className="px-3 sm:px-6"><CardTitle className="font-heading text-xs">Win probability, {home}</CardTitle></CardHeader>
      <CardContent className="space-y-2 px-3 sm:px-6">
        {series.length < 2 ? (
          <p className="text-sm text-dim">The line starts at tipoff.</p>
        ) : (
          <>
            <div className="flex items-stretch gap-2">
              <div className="flex w-9 shrink-0 flex-col justify-between text-xs text-dim" aria-hidden="true"><span>{home} 100</span><span>50</span><span>{away} 100</span></div>
              <svg viewBox="0 0 100 40" preserveAspectRatio="none" className="h-32 w-full min-w-0 bg-background" role="img"
                aria-label={`Win probability line for ${home}. Latest ${last ? Math.round(last.p * 100) : '?'} percent.`}>
                <line x1="0" x2="100" y1="20" y2="20" className="stroke-border" strokeWidth="1" vectorEffect="non-scaling-stroke" strokeDasharray="4 3" />
                {[12, 24, 36].map((q) => <line key={q} x1={(q / xmax) * 100} x2={(q / xmax) * 100} y1="0" y2="40" className="stroke-border" strokeWidth="1" vectorEffect="non-scaling-stroke" />)}
                <path d={d} fill="none" className="stroke-gold" strokeWidth="2" vectorEffect="non-scaling-stroke" strokeLinejoin="round" />
              </svg>
            </div>
            <div className="ml-11 flex justify-between text-xs text-dim"><span>Tip</span><span>Q2</span><span>Half</span><span>Q4</span><span>{xmax > REG_MIN ? 'OT' : 'End'}</span></div>
          </>
        )}
        <p className="text-xs text-dim">
          A statistical model, not a trained network: score margin, time left and the pre-game probability{hasPre ? '' : ' (none was recorded for this game, so it starts at 50%)'}. It ignores possession, fouls and who is on the floor. Overtime is outside what was evaluated.
        </p>
        {ev ? (
          <p className="text-xs text-dim">
            Evaluated on {ev.sample.test_games} past games it was not fitted on: mean Brier {ev.test.overall.brier_live.toFixed(3)} against {ev.test.overall.brier_pregame_only.toFixed(3)} for the pre-game number alone (lower is better). Details by game time are in the README. That is only {ev.sample.test_games} games from one stretch of one season.
            {ev.test.overall.brier_score_only < ev.test.overall.brier_live
              ? ` The same model with no pre-game prior scored ${ev.test.overall.brier_score_only.toFixed(3)}, so on this sample the prior did not help.`
              : ` With no pre-game prior it scored ${ev.test.overall.brier_score_only.toFixed(3)}.`}
          </p>
        ) : (
          <p className="text-xs text-dim">Evaluation numbers are unavailable right now.</p>
        )}
      </CardContent>
    </Card>
  )
}
