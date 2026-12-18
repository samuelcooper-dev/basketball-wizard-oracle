import { useEffect, useMemo, useState } from 'react'
import { Button } from '@/components/ui/8bit/button'
import { Progress } from '@/components/ui/8bit/progress'
import { getEntities, getLimitations, getPredictions, getSchedule } from '@/lib/data'
import { isMuted, setMuted, startMusic, subscribeAudio } from '@/lib/audio'
import { writeStore } from '@/lib/store'
import { MuteToggle } from './MuteToggle'

const BANNER = '/brand/battle-banner.webp'

function preloadImage(src: string): Promise<void> {
  return new Promise((res) => {
    const img = new Image()
    img.onload = img.onerror = () => res()
    img.src = src
  })
}

/** Loads data and assets, reports a real fraction. A failed item still counts as done, so the gate never sticks. */
async function preload(onStep: (done: number, total: number) => void): Promise<void> {
  const sched = await getSchedule().catch(() => null)
  const dates = sched ? [...new Set(sched.games.map((g) => g.date))].slice(-8) : []
  const tasks: Promise<unknown>[] = [
    preloadImage(BANNER), preloadImage('/brand/wizard.png'), getLimitations(), getEntities(),
    ...dates.map((d) => getPredictions(d)),
  ]
  const total = tasks.length + 1
  let done = 1
  onStep(done, total)
  await Promise.all(tasks.map((t) => t.catch(() => null).then(() => onStep(++done, total))))
}

export default function StartScreen({ onEnter }: { onEnter: () => void }) {
  const [frac, setFrac] = useState(0)
  const [ready, setReady] = useState(false)
  const muted = useMemoMuted()
  const embers = useMemo(() => Array.from({ length: 18 }, (_, i) => ({
    left: `${(i * 37) % 100}%`, delay: `${-(i * 1.7) % 9}s`, dur: `${7 + (i % 5)}s`, dx: `${(i % 2 ? 1 : -1) * (10 + (i % 4) * 8)}px`,
  })), [])

  useEffect(() => {
    let live = true
    preload((d, t) => live && setFrac(d / t)).then(() => live && (setFrac(1), setReady(true)))
    return () => { live = false }
  }, [])

  async function enter() {
    writeStore('session', 'bwo.entered', '1')
    await startMusic().catch(() => undefined)
    onEnter()
  }

  return (
    <div className="fixed inset-0 z-50 flex flex-col items-center justify-center overflow-hidden bg-background">
      <div className="absolute inset-0 bg-cover bg-center motion-safe:animate-drift" style={{ backgroundImage: `url(${BANNER})` }} aria-hidden />
      <div className="absolute inset-0 bg-gradient-to-b from-background/70 via-background/40 to-background/90" aria-hidden />
      <div className="pointer-events-none absolute inset-0 bg-cyan opacity-0 motion-safe:animate-flash" aria-hidden />
      <div className="pointer-events-none absolute inset-0 hidden overflow-hidden motion-safe:block" aria-hidden>
        {embers.map((e, i) => (
          <span key={i} className="absolute bottom-0 size-1 animate-ember bg-gold" style={{ left: e.left, animationDelay: e.delay, animationDuration: e.dur, ['--ember-dx' as string]: e.dx }} />
        ))}
      </div>
      <div className="absolute right-3 top-3 z-10"><MuteToggle muted={muted} /></div>
      <div className="relative z-10 flex w-full max-w-md flex-col items-center gap-6 px-6 text-center">
        <img src="/brand/wizard.png" alt="" width={128} height={128} fetchPriority="high" className="w-32 drop-shadow-[0_0_24px_rgba(152,120,248,0.6)]" />
        <h1 className="font-heading text-lg leading-relaxed text-gold sm:text-2xl">Basketball Wizard<br />The Oracle</h1>
        <p className="text-sm text-dim">The Oracle reads the stars, then the box scores.</p>
        <div className="w-full" role="status" aria-live="polite">
          <Progress value={Math.round(frac * 100)} variant="retro" aria-label="Loading prophecies" />
          <p className="mt-2 text-xs text-dim">{ready ? 'The Oracle is ready' : `Gathering prophecies ${Math.round(frac * 100)}%`}</p>
        </div>
        <Button type="button" onClick={enter} disabled={!ready} className="w-full max-w-xs">Enter</Button>
        <p className="text-xs text-dim">Music starts when you press Enter. Use the speaker button to mute.</p>
      </div>
    </div>
  )
}

function useMemoMuted(): boolean {
  const [m, setM] = useState(isMuted())
  useEffect(() => subscribeAudio(() => setM(isMuted())), [])
  return m
}
export { setMuted }
