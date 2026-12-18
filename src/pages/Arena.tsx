import { useEffect, useMemo, useState } from 'react'
import { Button } from '@/components/ui/8bit/button'
import { Badge } from '@/components/ui/8bit/badge'
import { Empty, EmptyDescription, EmptyHeader, EmptyTitle } from '@/components/ui/8bit/empty'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/8bit/tabs'
import BoxScore from '@/components/arena/BoxScore'
import CombatLog from '@/components/arena/CombatLog'
import { RefreshButton, StaleBanner, UpdatedAgo } from '@/components/arena/FeedStatus'
import Projections from '@/components/arena/Projections'
import Scoreboard, { statusText } from '@/components/arena/Scoreboard'
import ShotChart from '@/components/arena/ShotChart'
import WinProbChart, { useWinSeries } from '@/components/arena/WinProbChart'
import { useAsync } from '@/hooks/useAsync'
import { getLiveEval, getPredictions, getSchedule, type GamePred } from '@/lib/data'
import { liveConfigured, useLiveBoard, useLiveGame, type BoardEvent } from '@/lib/live'
import { ratePlays } from '@/lib/plays'
import { gameTime, liveProb } from '@/lib/winprob'

const etToday = () => new Date().toLocaleDateString('en-CA', { timeZone: 'America/New_York' })
const compact = (iso: string) => iso.replaceAll('-', '')
function shift(iso: string, n: number) {
  const d = new Date(`${iso}T12:00:00Z`)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}
const HEADLINE = 'statistical'

async function loadPre(gameId: string, startIso: string | undefined): Promise<GamePred | null> {
  const sch = await getSchedule().catch(() => null)
  const g = sch?.games.find((x) => x.id === gameId)
  const date = g?.date ?? (startIso ? new Date(startIso).toLocaleDateString('en-CA', { timeZone: 'America/New_York' }) : null)
  if (!date) return null
  const preds = await getPredictions(date).catch(() => [] as GamePred[])
  return preds.find((p) => p.game_id === gameId) ?? null
}

function Rail({ events, picked, onPick }: { events: BoardEvent[]; picked: string | null; onPick: (id: string) => void }) {
  return (
    <ul className="flex gap-2 overflow-x-auto pb-1 [scrollbar-width:thin]" aria-label="Games on this date">
      {events.map((e) => {
        const s = statusText(e.state, e.detail, e.period, e.clock, e.start)
        return (
          <li key={e.id} className="shrink-0">
            <Button type="button" size="sm" variant={picked === e.id ? 'default' : 'outline'} font="normal" aria-pressed={picked === e.id} onClick={() => onPick(e.id)}
              className="h-auto flex-col items-start gap-0 py-1 font-sans!">
              <span className="text-xs font-semibold">{e.away.abbr} {e.state === 'pre' ? '' : e.away.score} @ {e.home.abbr} {e.state === 'pre' ? '' : e.home.score}</span>
              <span className={`text-xs ${picked === e.id ? 'text-primary-foreground' : s.live ? 'text-danger' : 'text-dim'}`}>{s.live ? 'LIVE ' : ''}{s.label}</span>
            </Button>
          </li>
        )
      })}
    </ul>
  )
}

export default function Arena() {
  const [date, setDate] = useState<string | null>(null)
  const board = useLiveBoard(date ? compact(date) : null)
  const [chosen, setChosen] = useState<string | null>(() => new URLSearchParams(window.location.search).get('game'))
  const events = board.data?.events ?? []
  const picked = chosen ?? (events.find((e) => e.state === 'in') ?? events[0])?.id ?? null
  const event = events.find((e) => e.id === picked) ?? null
  const { feed, snap, latency } = useLiveGame(picked)
  const ev = useAsync(getLiveEval, [])
  const pre = useAsync(picked ? () => loadPre(picked, event?.start) : null, [picked])

  useEffect(() => {
    const u = new URL(window.location.href)
    if (picked) u.searchParams.set('game', picked)
    window.history.replaceState({}, '', u)
  }, [picked])

  const sigma = ev.status === 'ok' ? ev.data.sigma_per_sqrt_min : null
  const preGame = pre.status === 'ok' ? pre.data : null
  const pPre = preGame?.game[HEADLINE]?.home_win_prob ?? 0.5
  const plays = useMemo(() => snap?.plays ?? [], [snap])
  const rated = useMemo(() => ratePlays(plays), [plays])
  const series = useWinSeries(plays, pPre, sigma)

  const st = snap?.status
  const live = st?.state === 'in'
  const home = snap?.home ?? event?.home
  const away = snap?.away ?? event?.away
  const state = st?.state ?? event?.state ?? 'pre'
  const period = st?.period || event?.period || 0
  const clk = st?.clock || event?.clock || ''
  const detail = st?.detail ?? event?.detail ?? ''
  const margin = home && away ? home.score - away.score : 0
  const gt = gameTime(period, clk)
  const pNow = sigma !== null && home && state !== 'pre'
    ? state === 'post' ? (margin > 0 ? 1 : 0) : liveProb(margin, period, clk, pPre, sigma).p
    : null
  const pNote = state === 'post' ? undefined : gt.ot ? 'Overtime is outside what the model was evaluated on.' : preGame ? undefined : 'No pre-game prophecy for this game, so it starts from 50%.'
  const polling = live

  const goDay = (d: string) => { setDate(d); setChosen(null) }
  const shown = board.data?.date ?? date ?? etToday()
  const today = etToday()

  return (
    <div className="space-y-4 px-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h1 className="w-full font-heading text-sm text-gold sm:w-auto">The Arena</h1>
        <div className="flex items-center gap-2">
          <Button type="button" size="sm" variant="outline" font="normal" className="font-sans!" aria-label="Previous day" disabled={shown <= shift(today, -7)} onClick={() => goDay(shift(shown, -1))}>&lt;</Button>
          <span className="min-w-20 text-center text-sm tabular-nums" aria-live="polite">{shown}</span>
          <Button type="button" size="sm" variant="outline" font="normal" className="font-sans!" aria-label="Next day" disabled={shown >= shift(today, 7)} onClick={() => goDay(shift(shown, 1))}>&gt;</Button>
          {date !== null && <Button type="button" size="sm" variant="ghost" font="normal" className="font-sans!" onClick={() => goDay(today)}>Today</Button>}
        </div>
      </div>

      <StaleBanner feed={board} live={events.some((e) => e.state === 'in')} what="scoreboard" />
      {picked && feed.data && <StaleBanner feed={feed} live={!!live} what="game" />}

      {board.loading && liveConfigured() && <div className="space-y-3"><Skeleton className="h-12 w-full" /><Skeleton className="h-48 w-full" /></div>}

      {!board.loading && events.length === 0 && (
        <Empty>
          <EmptyHeader>
            <EmptyTitle>{board.data ? 'No games on this date' : 'No live data'}</EmptyTitle>
            <EmptyDescription>{board.data ? 'Pick another day with the arrows.' : 'The scoreboard could not be loaded. The rest of the site still works.'}</EmptyDescription>
          </EmptyHeader>
        </Empty>
      )}

      {events.length > 0 && <Rail events={events} picked={picked} onPick={(id) => setChosen(id)} />}

      {picked && home && away && (
        <>
          <Scoreboard home={home} away={away} state={state} detail={detail} period={period} clock={clk} start={event?.start} pHome={pNow} pHomeNote={pNote} />
          <div className="flex flex-wrap items-center justify-between gap-2">
            <UpdatedAgo feed={feed} polling={polling} />
            <RefreshButton onClick={feed.refresh} />
          </div>
          {feed.loading && !snap && <Skeleton className="h-48 w-full" />}
          {snap && (
            <>
              <WinProbChart series={series} home={home.abbr} away={away.abbr} ev={ev.status === 'ok' ? ev.data : null} hasPre={!!preGame} />
              <Tabs defaultValue="log">
                <TabsList className="grid h-auto w-full grid-cols-2 sm:grid-cols-4">
                  <TabsTrigger value="log">Combat log</TabsTrigger>
                  <TabsTrigger value="box">Box score</TabsTrigger>
                  <TabsTrigger value="proj">Projections</TabsTrigger>
                  <TabsTrigger value="shots">Shot chart</TabsTrigger>
                </TabsList>
                <TabsContent value="log" className="pt-3 [&_*]:font-sans!"><CombatLog plays={rated} homeId={home.id} home={home.abbr} away={away.abbr} /></TabsContent>
                <TabsContent value="box" className="pt-3 [&_*]:font-sans!"><BoxScore home={home} away={away} box={snap.box} /></TabsContent>
                <TabsContent value="proj" className="pt-3 [&_*]:font-sans!"><Projections pre={preGame} home={home} away={away} box={snap.box} state={state} gameMinLeft={gt.ot ? gt.left : gt.left} /></TabsContent>
                <TabsContent value="shots" className="pt-3 [&_*]:font-sans!"><ShotChart plays={plays} homeId={home.id} home={home.abbr} away={away.abbr} available={snap.shot_chart} /></TabsContent>
              </Tabs>
              <details className="text-xs text-dim">
                <summary className="cursor-pointer py-1">Feed health</summary>
                <ul className="list-disc space-y-1 pl-5">
                  <li>Served from: {feed.servedFrom || 'unknown'}. ESPN last answered HTTP {feed.upstreamStatus ?? 'unknown'}.</li>
                  <li>Polling: {polling ? 'every 15 s, slower at halftime and in timeouts, off while this tab is hidden' : 'off, because this game is not live'}.</li>
                  <li>{latency.n > 0 ? <>Play to screen delay over the last {latency.n} plays: median {latency.median?.toFixed(0)} s, 95th percentile {latency.p95?.toFixed(0)} s. It includes ESPN's own delay, the Worker's cache and our polling gap.</> : 'Play to screen delay appears once a live game has produced new plays while this page is open.'}</li>
                </ul>
              </details>
            </>
          )}
        </>
      )}
      <p className="text-xs text-dim">Scores and plays come from ESPN's unofficial feed through a rate limited relay. It can lag or fail, and then the page says so. {live && <Badge font="normal" variant="secondary">Live</Badge>}</p>
    </div>
  )
}
