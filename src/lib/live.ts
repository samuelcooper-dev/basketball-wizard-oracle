import { useCallback, useEffect, useRef, useState } from 'react'
import { LIVE_API_URL } from './liveConfig'
import type { Play } from './plays'

// ---------- Worker payloads (see worker/src/shape.ts) ----------
export interface BoardTeam { id: number; abbr: string; name: string; logo: string; score: number }
export interface BoardEvent { id: string; start: string; state: string; name: string; detail: string; period: number; clock: string; home: BoardTeam; away: BoardTeam }
export interface Board { date: string; events: BoardEvent[] }
export interface BoxPlayer { id: number; name: string; pos: string; starter: boolean; dnp: boolean; stats: Record<string, string> }
export interface GameSnap {
  id: string
  status: { state: string; name: string; detail: string; period: number; clock: string; lastType: string }
  home: BoardTeam; away: BoardTeam
  plays: Play[]; plays_total?: number
  box: { home: BoxPlayer[]; away: BoxPlayer[] }
  shot_chart: boolean
}
interface Envelope<T> {
  ok: boolean; fetched_at: string; age_s: number; stale: boolean; stale_reason: string | null
  upstream_status: number; served_from: string; backoff_s: number; data: T; error?: string
}

export interface Feed<T> {
  data: T | null
  /** Seconds old at the moment we received it, per the Worker (not our clock). */
  ageAtReceipt: number
  receivedAt: number
  /** The Worker says its copy is old, or our last poll failed. */
  stale: boolean
  reason: string
  failures: number
  servedFrom: string
  upstreamStatus: number | null
  loading: boolean
}
const EMPTY: Feed<never> = { data: null, ageAtReceipt: 0, receivedAt: 0, stale: false, reason: '', failures: 0, servedFrom: '', upstreamStatus: null, loading: true }

export const MIN_POLL_MS = 15_000
const TIMEOUT_MS = 10_000
export const liveConfigured = () => LIVE_API_URL !== ''

async function getEnvelope<T>(path: string): Promise<Envelope<T>> {
  if (!liveConfigured()) throw new Error('The live feed is not deployed yet')
  const ctl = new AbortController()
  const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS)
  try {
    const r = await fetch(`${LIVE_API_URL}${path}`, { signal: ctl.signal })
    const body = (await r.json().catch(() => null)) as Envelope<T> | null
    if (!r.ok || !body?.ok) throw new Error(body?.error ?? `HTTP ${r.status}`)
    return body
  } finally {
    clearTimeout(timer)
  }
}

/**
 * Polls a Worker path. Rules, all from the live data plan:
 *  - never faster than 15 s, with exponential backoff (15, 30, 60, 120 s) after failures
 *  - nothing while the tab is hidden, and one catch-up poll when it comes back
 *  - `nextDelay(data)` returns the wait, or null to stop (game not live)
 *  - on failure the last good data stays on screen and `stale` is set
 */
export function useLiveFeed<T>(
  path: string | null,
  nextDelay: (data: T) => number | null,
  onData?: (env: Envelope<T>, receivedAt: number) => void,
  pathFor?: () => string,
): Feed<T> & { refresh: () => void } {
  const [feed, setFeed] = useState<Feed<T>>(EMPTY as Feed<T>)
  const timer = useRef<number | null>(null)
  const lastAt = useRef(0)
  const failures = useRef(0)
  const dataRef = useRef<T | null>(null)
  const stopped = useRef(false)
  const tickRef = useRef<() => void>(() => undefined)
  const cb = useRef({ nextDelay, onData, pathFor })
  cb.current = { nextDelay, onData, pathFor }

  const schedule = useCallback((ms: number | null) => {
    if (timer.current !== null) window.clearTimeout(timer.current)
    timer.current = null
    if (ms === null || document.hidden) return
    timer.current = window.setTimeout(() => tickRef.current(), Math.max(ms, MIN_POLL_MS))
  }, [])

  useEffect(() => {
    if (!path) { setFeed(EMPTY as Feed<T>); return }
    stopped.current = false
    dataRef.current = null
    failures.current = 0
    lastAt.current = 0
    setFeed(EMPTY as Feed<T>)
    const tick = async () => {
      if (stopped.current || document.hidden) return
      // Never closer than 15 s to the last request for this feed.
      const gap = Date.now() - lastAt.current
      if (lastAt.current && gap < MIN_POLL_MS) { schedule(MIN_POLL_MS - gap); return }
      lastAt.current = Date.now()
      try {
        const env = await getEnvelope<T>(cb.current.pathFor ? cb.current.pathFor() : path)
        if (stopped.current) return
        const now = Date.now()
        failures.current = 0
        dataRef.current = env.data
        cb.current.onData?.(env, now)
        setFeed({ data: env.data, ageAtReceipt: env.age_s, receivedAt: now, stale: env.stale, reason: env.stale_reason ?? '', failures: 0, servedFrom: env.served_from, upstreamStatus: env.upstream_status, loading: false })
        schedule(cb.current.nextDelay(env.data))
      } catch (e) {
        if (stopped.current) return
        failures.current += 1
        const reason = e instanceof Error ? (e.name === 'AbortError' ? 'The feed timed out' : e.message) : 'The feed failed'
        setFeed((f) => ({ ...f, stale: true, reason, failures: failures.current, loading: false }))
        // 15, 30, 60, 120 s. Keep trying while the game could still be live, slowly.
        schedule(Math.min(MIN_POLL_MS * 2 ** (failures.current - 1), 120_000))
      }
    }
    tickRef.current = tick
    void tick()
    const vis = () => {
      if (document.hidden) { if (timer.current !== null) window.clearTimeout(timer.current); timer.current = null; return }
      // Back on screen: poll now if we are due, otherwise at the normal time.
      const d = dataRef.current
      const wait = d ? cb.current.nextDelay(d) : MIN_POLL_MS
      if (wait === null && d) return
      const since = Date.now() - lastAt.current
      schedule(Math.max(0, (wait ?? MIN_POLL_MS) - since))
    }
    document.addEventListener('visibilitychange', vis)
    return () => {
      stopped.current = true
      document.removeEventListener('visibilitychange', vis)
      if (timer.current !== null) window.clearTimeout(timer.current)
    }
  }, [path, schedule])

  const refresh = useCallback(() => {
    // Manual refresh respects the same 15 s floor.
    schedule(Math.max(0, MIN_POLL_MS - (Date.now() - lastAt.current)))
  }, [schedule])
  return { ...feed, refresh }
}

/** Re-renders every second so "Updated Ns ago" counts. */
export function useNow(ms = 1000): number {
  const [now, setNow] = useState(Date.now())
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), ms)
    return () => window.clearInterval(t)
  }, [ms])
  return now
}

export const ageSeconds = (f: { ageAtReceipt: number; receivedAt: number }, now: number) => Math.max(0, Math.round(f.ageAtReceipt + (now - f.receivedAt) / 1000))

// ---------- cadence ----------
const isHalftime = (s: GameSnap['status']) => s.name === 'STATUS_HALFTIME' || /halftime|end of/i.test(s.detail)
/** Wait before the next poll of a game, or null to stop. Only live games are polled. */
export function gameDelay(g: GameSnap): number | null {
  if (g.status.state !== 'in') return null
  if (isHalftime(g.status)) return 60_000
  if (/timeout/i.test(g.status.lastType)) return 30_000
  return 15_000
}
export function boardDelay(b: Board): number {
  return b.events.some((e) => e.state === 'in') ? 30_000 : 300_000
}

// ---------- the game feed: new plays only after the first poll ----------
export interface LatencyStats { n: number; median: number | null; p95: number | null; last: number | null }

export function useLiveGame(gameId: string | null) {
  const plays = useRef<Play[]>([])
  const [snap, setSnap] = useState<GameSnap | null>(null)
  const delays = useRef<number[]>([])
  const newest = useRef(0)
  const [lat, setLat] = useState<LatencyStats>({ n: 0, median: null, p95: null, last: null })

  // Declared before the feed so that, when the game changes, the old plays are gone before the first request is built.
  useEffect(() => {
    plays.current = []
    delays.current = []
    newest.current = 0
    setSnap(null)
    setLat({ n: 0, median: null, p95: null, last: null })
  }, [gameId])

  const feed = useLiveFeed<GameSnap>(
    gameId ? `/api/game/${gameId}` : null,
    gameDelay,
    (env, receivedAt) => {
      const d = env.data
      // After a failure the relay may hand back an older copy. Never let it replace what is already on screen.
      const at = Date.parse(env.fetched_at)
      if (Number.isFinite(at) && at < newest.current) return
      if (Number.isFinite(at)) newest.current = at
      const incoming = d.plays ?? []
      const held = plays.current
      const total = d.plays_total ?? incoming.length
      let merged: Play[]
      if (!held.length || total < held.length) merged = incoming
      else {
        const seen = new Set(held.map((p) => p.n))
        merged = held.concat(incoming.filter((p) => !seen.has(p.n)))
      }
      // Time from a play happening (ESPN wall clock) to it being on this screen. Only meaningful while live.
      if (held.length && d.status.state === 'in') {
        for (const p of merged.slice(held.length)) {
          const t = Date.parse(p.w)
          if (Number.isFinite(t)) delays.current.push(Math.max(0, (receivedAt - t) / 1000))
        }
        delays.current = delays.current.slice(-300)
        const s = [...delays.current].sort((a, b) => a - b)
        if (s.length) setLat({ n: s.length, median: s[Math.floor(s.length / 2)], p95: s[Math.min(s.length - 1, Math.floor(s.length * 0.95))], last: delays.current[delays.current.length - 1] })
      }
      plays.current = merged
      setSnap({ ...d, plays: merged })
    },
    () => {
      const last = plays.current.length ? plays.current[plays.current.length - 1].n : null
      return `/api/game/${gameId}${last !== null ? `?after=${last}` : ''}`
    },
  )
  return { feed, snap, latency: lat }
}

export function useLiveBoard(date: string | null) {
  return useLiveFeed<Board>(`/api/scoreboard${date ? `?date=${date}` : ''}`, boardDelay)
}
