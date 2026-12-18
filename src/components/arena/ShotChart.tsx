import { useState } from 'react'
import { Button } from '@/components/ui/8bit/button'
import type { Play } from '@/lib/plays'

// ESPN shot coordinates: x runs across the court (0 to 50 ft), y is distance up the court from the baseline.
// Both teams' shots are reported toward the same basket, so one half court shows everything.
// The rim is at about (25, 1.5): a 25 ft three-pointer listed at (43, 19) sits 25.1 ft from that point.
const RIM = { x: 25, y: 1.5 }
const H = 47
const fy = (y: number) => H - y

const isShot = (p: Play) => p.sh && p.x !== null && p.y !== null && p.pa >= 2 && !/free throw/i.test(p.ty)

export default function ShotChart({ plays, homeId, home, away, available }: { plays: Play[]; homeId: number; home: string; away: string; available: boolean }) {
  const [side, setSide] = useState<'both' | 'home' | 'away'>('both')
  if (!available) return <p className="text-sm text-dim">ESPN sent no shot coordinates for this game, so there is no shot chart.</p>
  const shots = plays.filter(isShot).filter((p) => side === 'both' || (side === 'home') === (p.tm === homeId))
  const made = shots.filter((p) => p.sc).length
  const three = shots.filter((p) => p.pa === 3)
  const threeMade = three.filter((p) => p.sc).length
  const arcY = RIM.y + Math.sqrt(23.75 ** 2 - 22 ** 2)
  return (
    <div className="space-y-2">
      <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Which team">
        {(['both', 'away', 'home'] as const).map((s) => (
          <Button key={s} type="button" size="sm" variant={side === s ? 'default' : 'outline'} font="normal" className="font-sans!" aria-pressed={side === s} onClick={() => setSide(s)}>
            {s === 'both' ? 'Both teams' : s === 'home' ? home : away}
          </Button>
        ))}
      </div>
      <svg viewBox={`-1 -1 52 ${H + 2}`} className="mx-auto w-full max-w-md bg-background" role="img"
        aria-label={`Shot chart: ${made} of ${shots.length} field goals made, ${threeMade} of ${three.length} threes`}>
        <g className="fill-none stroke-border" strokeWidth="0.4">
          <rect x="0" y="0" width="50" height={H} />
          <rect x="17" y={fy(19)} width="16" height="19" />
          <circle cx="25" cy={fy(19)} r="6" />
          <path d={`M19,${fy(RIM.y + 2)} A4,4 0 0 1 31,${fy(RIM.y + 2)}`} />
          <path d={`M3,${fy(0)} L3,${fy(arcY)} A23.75,23.75 0 0 1 47,${fy(arcY)} L47,${fy(0)}`} />
          <line x1="22" x2="28" y1={fy(-0.5)} y2={fy(-0.5)} />
        </g>
        <circle cx={RIM.x} cy={fy(RIM.y)} r="0.9" className="fill-none stroke-gold" strokeWidth="0.4" />
        {shots.map((p) => (
          p.sc
            ? <circle key={p.n} cx={p.x as number} cy={fy(p.y as number)} r="0.9" className="fill-success stroke-background" strokeWidth="0.2"><title>{p.tx}</title></circle>
            : <path key={p.n} d={`M${(p.x as number) - 0.8},${fy(p.y as number) - 0.8} l1.6,1.6 m0,-1.6 l-1.6,1.6`} className="stroke-danger" strokeWidth="0.5" fill="none"><title>{p.tx}</title></path>
        ))}
      </svg>
      <p className="text-xs text-dim">
        <span className="text-success">Dot</span> made, <span className="text-danger">cross</span> missed. {made} of {shots.length} field goals, {threeMade} of {three.length} threes. Both teams are drawn at the same basket. The rim position is estimated from the data, so treat distances as approximate.
      </p>
    </div>
  )
}
