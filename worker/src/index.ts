// Live proxy for The Arena. Rate limit rules (SPEC.md, Live data plan):
//  - never burst: every upstream call goes through one queue in one Durable Object, at least 1 s apart, overall
//  - one game at most every 15 s (snapshot TTL), slower at halftime, in timeouts, before tipoff and after the final
//  - a game summary is fetched only when a viewer asks for it, never in the background
//  - 429 and 403 start an exponential backoff with no upstream calls at all while it lasts. No retry tricks, no header games
//  - on any failure serve the last good copy, marked stale
//  - LIVE_ENABLED=false stops everything. Request counts are kept per hour and exposed at /api/status
import { DurableObject } from 'cloudflare:workers'
import { gameTtlMs, scoreboardTtlMs, shapeScoreboard, shapeSummary } from './shape'

export interface Env {
  GATE: DurableObjectNamespace<Gate>
  LAST_GOOD?: KVNamespace
  SITE_ORIGINS: string
  LIVE_ENABLED: string
  /** Test only: points the Worker at a local mock instead of ESPN. Never set in wrangler.toml. */
  UPSTREAM_BASE?: string
}

const ESPN_DEFAULT = 'https://site.api.espn.com/apis/site/v2/sports/basketball/nba'
const UA = 'basketball-wizard-oracle-live/1.0 (free non-commercial fan project)'
const MIN_GAP_MS = 1000 // at most 1 upstream request per second, overall
const MIN_KEY_MS = 15_000 // the same game or board is never fetched more often than this
const KV_MIN_MS = 120_000 // last good copy written at most every 2 minutes per key
const NOT_FOUND_MS = 300_000
const TIMEOUT_MS = 8000
const KEEP_HOURS = 72
const MAX_KEYS = 40

type Kind = 'scoreboard' | 'game'
interface Snap { at: number; ttl: number; data: any; status: number }
interface Hour { req: number; hit: number; stale: number; up: number; s200: number; s429: number; s403: number; s404: number; s5xx: number; other: number; timeout: number; kvw: number; kvr: number; disabled: number; fail: number }
interface Persist {
  lastFetch: Record<string, number>
  lastKv: Record<string, number>
  backoffUntil: number
  backoffStep: number
  last?: { at: number; status: number; ms: number; key: string }
  hours: Record<string, Hour>
}

const emptyHour = (): Hour => ({ req: 0, hit: 0, stale: 0, up: 0, s200: 0, s429: 0, s403: 0, s404: 0, s5xx: 0, other: 0, timeout: 0, kvw: 0, kvr: 0, disabled: 0, fail: 0 })
const hourKey = (t: number) => new Date(t).toISOString().slice(0, 13)
const json = (body: unknown, status = 200, extra: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json', 'cache-control': 'no-store', ...extra } })

function corsHeaders(req: Request, env: Env): Record<string, string> {
  const origin = req.headers.get('origin')
  const allowed = (env.SITE_ORIGINS || '').split(',').map((s) => s.trim()).filter(Boolean)
  if (origin && allowed.includes(origin)) {
    return { 'access-control-allow-origin': origin, vary: 'Origin', 'access-control-allow-methods': 'GET, OPTIONS', 'access-control-max-age': '600' }
  }
  return { vary: 'Origin' }
}

export default {
  async fetch(req: Request, env: Env): Promise<Response> {
    const cors = corsHeaders(req, env)
    if (req.method === 'OPTIONS') return new Response(null, { status: 204, headers: cors })
    if (req.method !== 'GET') return json({ ok: false, error: 'method not allowed' }, 405, cors)
    const url = new URL(req.url)
    if (!url.pathname.startsWith('/api/')) return json({ ok: false, error: 'not found' }, 404, cors)
    const stub = env.GATE.get(env.GATE.idFromName('gate'))
    const res = await stub.fetch(req)
    const out = new Response(res.body, res)
    for (const [k, v] of Object.entries(cors)) out.headers.set(k, v)
    return out
  },
}

export class Gate extends DurableObject<Env> {
  private mem = new Map<string, Snap>()
  private inflight = new Map<string, Promise<void>>()
  private chain: Promise<unknown> = Promise.resolve()
  private lastUpstreamAt = 0
  private p: Persist = { lastFetch: {}, lastKv: {}, backoffUntil: 0, backoffStep: 0, hours: {} }
  private dirtyAt = 0
  private get espn() { return this.env.UPSTREAM_BASE || ESPN_DEFAULT }

  constructor(ctx: DurableObjectState, env: Env) {
    super(ctx, env)
    ctx.blockConcurrencyWhile(async () => {
      const saved = await ctx.storage.get<Persist>('state')
      if (saved) this.p = { ...this.p, ...saved }
      // Idle objects are evicted and lose memory. Snapshots are kept in the object's own storage so a cold start can reuse a fresh one.
      const old = await ctx.storage.list<Snap>({ prefix: 'snap:' })
      const drop = [...old.entries()].filter(([, v]) => Date.now() - v.at > 86_400_000).map(([k]) => k)
      if (drop.length) await ctx.storage.delete(drop)
    })
  }

  private hour(): Hour {
    const k = hourKey(Date.now())
    if (!this.p.hours[k]) {
      this.p.hours[k] = emptyHour()
      const keys = Object.keys(this.p.hours).sort()
      for (const old of keys.slice(0, Math.max(0, keys.length - KEEP_HOURS))) delete this.p.hours[old]
    }
    return this.p.hours[k]
  }

  private async persist(force = false) {
    const now = Date.now()
    if (!force && now - this.dirtyAt < 30_000) return
    this.dirtyAt = now
    await this.ctx.storage.put('state', this.p)
  }

  async fetch(req: Request): Promise<Response> {
    const url = new URL(req.url)
    const h = this.hour()
    h.req++
    try {
      if (url.pathname === '/api/status') return json(this.status())
      if (this.env.LIVE_ENABLED !== 'true') {
        h.disabled++
        return json({ ok: false, disabled: true, error: 'Live feed is switched off (kill switch).' }, 503)
      }
      if (url.pathname === '/api/scoreboard') {
        const date = url.searchParams.get('date') ?? ''
        if (date && !/^\d{8}$/.test(date)) return json({ ok: false, error: 'bad date' }, 400)
        const r = await this.serve('scoreboard', date ? `sb:${date}` : 'sb:default', date ? `${this.espn}/scoreboard?dates=${date}` : `${this.espn}/scoreboard`)
        return this.reply(r)
      }
      const g = url.pathname.match(/^\/api\/game\/(\d{6,12})$/)
      if (g) {
        const r = await this.serve('game', `g:${g[1]}`, `${this.espn}/summary?event=${g[1]}`)
        const after = parseInt(url.searchParams.get('after') ?? '', 10)
        return this.reply(r, Number.isFinite(after) ? after : null)
      }
      if (url.pathname === '/api/probe') return json(await this.probe(url.searchParams.get('game')))
      return json({ ok: false, error: 'not found' }, 404)
    } catch (e) {
      h.fail++
      return json({ ok: false, error: e instanceof Error ? e.message : 'error' }, 500)
    } finally {
      await this.persist()
    }
  }

  /** Shape the response envelope. `after` keeps only plays with a higher sequence number. */
  private reply(r: Served, after: number | null = null): Response {
    if (!r.snap) return json({ ok: false, error: r.reason, upstream_status: r.upstreamStatus, backoff_s: this.backoffLeft() }, r.upstreamStatus === 404 ? 404 : 503)
    let data = r.snap.data
    if (after !== null && Array.isArray(data?.plays)) data = { ...data, plays: data.plays.filter((p: any) => p.n > after), plays_total: data.plays.length }
    return json({
      ok: true, fetched_at: new Date(r.snap.at).toISOString(), age_s: Math.round((Date.now() - r.snap.at) / 1000),
      stale: r.stale, stale_reason: r.stale ? r.reason : null, upstream_status: r.snap.status, served_from: r.from, backoff_s: this.backoffLeft(), data,
    })
  }

  private backoffLeft() { return Math.max(0, Math.ceil((this.p.backoffUntil - Date.now()) / 1000)) }

  /** Fresh from memory if inside its TTL, otherwise refresh through the gate, otherwise last good. */
  private async serve(kind: Kind, key: string, url: string): Promise<Served> {
    const h = this.hour()
    const now = Date.now()
    const m = this.mem.get(key)
    if (m && now - m.at < m.ttl) { h.hit++; return { snap: m, stale: false, from: 'cache', reason: '' } }
    if (!this.mem.has(key) && this.mem.size >= MAX_KEYS) {
      const oldest = [...this.mem.entries()].sort((a, b) => a[1].at - b[1].at)[0]
      if (oldest) this.mem.delete(oldest[0])
    }
    if (!m) {
      const saved = await this.ctx.storage.get<Snap>(`snap:${key}`)
      if (saved && Date.now() - saved.at < saved.ttl) { this.mem.set(key, saved); h.hit++; return { snap: saved, stale: false, from: 'cache', reason: '' } }
    }
    let pending = this.inflight.get(key)
    if (!pending) {
      pending = this.enqueue(kind, key, url).finally(() => this.inflight.delete(key))
      this.inflight.set(key, pending)
    }
    const fetchedBefore = this.p.lastFetch[key]
    await pending
    const after = this.mem.get(key)
    const t = Date.now()
    if (after && t - after.at < after.ttl) return { snap: after, stale: false, from: this.p.lastFetch[key] !== fetchedBefore ? 'upstream' : 'cache', reason: '' }
    return this.lastGood(key, this.p.backoffUntil > t ? 'backoff' : 'upstream-unavailable', after)
  }

  private async lastGood(key: string, reason: string, memSnap?: Snap): Promise<Served> {
    const h = this.hour()
    h.stale++
    if (memSnap) return { snap: memSnap, stale: true, from: 'memory', reason }
    const kv = this.env.LAST_GOOD
    if (kv) {
      try {
        h.kvr++
        const v = await kv.get<{ at: number; data: any }>(key, 'json')
        if (v?.data) {
          const snap: Snap = { at: v.at, ttl: 0, data: v.data, status: 200 }
          this.mem.set(key, snap)
          return { snap, stale: true, from: 'kv', reason }
        }
      } catch { /* KV is optional */ }
    }
    return { snap: null, stale: true, from: 'none', reason: `${reason}: no last good copy`, upstreamStatus: this.p.last?.status }
  }

  /** One at a time. Waits out the 1 second gap, re-checks the cache, the per-key interval and the backoff. */
  private enqueue(kind: Kind, key: string, url: string): Promise<void> {
    const run = async () => {
      const h = this.hour()
      let now = Date.now()
      const m = this.mem.get(key)
      if (m && now - m.at < m.ttl) return
      if (this.p.backoffUntil > now) return
      const since = now - (this.p.lastFetch[key] ?? 0)
      if (since < MIN_KEY_MS) {
        // Cold start or an eviction lost the cache, but this key was fetched very recently. Do not refetch.
        return
      }
      const wait = this.lastUpstreamAt + MIN_GAP_MS - now
      if (wait > 0) await new Promise((r) => setTimeout(r, wait))
      now = Date.now()
      this.lastUpstreamAt = now
      this.p.lastFetch[key] = now
      const keys = Object.keys(this.p.lastFetch)
      if (keys.length > 200) for (const k of keys.sort((a, b) => this.p.lastFetch[a] - this.p.lastFetch[b]).slice(0, keys.length - 100)) delete this.p.lastFetch[k]
      h.up++
      let status = 0
      let body: any = null
      const t0 = Date.now()
      try {
        const res = await fetch(url, { headers: { 'user-agent': UA, accept: 'application/json' }, signal: AbortSignal.timeout(TIMEOUT_MS) })
        status = res.status
        if (res.ok) body = await res.json()
      } catch (e) {
        status = 0
        h.timeout++
        void e
      }
      this.p.last = { at: Date.now(), status, ms: Date.now() - t0, key }
      if (status === 200 && body) {
        h.s200++
        this.p.backoffStep = 0
        this.p.backoffUntil = 0
        const data = kind === 'game' ? shapeSummary(body) : shapeScoreboard(body)
        const ttl = kind === 'game' ? gameTtlMs(data as any) : scoreboardTtlMs(data as any)
        const snap: Snap = { at: Date.now(), ttl, data, status: 200 }
        this.mem.set(key, snap)
        await this.ctx.storage.put(`snap:${key}`, snap)
        await this.maybeKv(key, snap)
      } else if (status === 404) {
        h.s404++
        this.mem.set(key, { at: Date.now(), ttl: NOT_FOUND_MS, data: null, status: 404 })
        this.mem.delete(key)
        this.p.lastFetch[key] = Date.now() + NOT_FOUND_MS - MIN_KEY_MS
      } else {
        if (status === 429) h.s429++
        else if (status === 403) h.s403++
        else if (status >= 500) h.s5xx++
        else if (status !== 0) h.other++
        // 429 and 403 are treated as "stop". Exponential: 2, 4, 8, 16 minutes, capped at 30. Other failures start at 30 s, cap 5 min.
        const hard = status === 429 || status === 403
        const step = Math.min(this.p.backoffStep + 1, 10)
        this.p.backoffStep = step
        const ms = hard ? Math.min(60_000 * 2 ** step, 1_800_000) : Math.min(15_000 * 2 ** step, 300_000)
        this.p.backoffUntil = Date.now() + ms
      }
      await this.persist(true)
    }
    const next = this.chain.then(run, run)
    this.chain = next.catch(() => undefined)
    return next as Promise<void>
  }

  private async maybeKv(key: string, snap: Snap) {
    const kv = this.env.LAST_GOOD
    if (!kv) return
    if (Date.now() - (this.p.lastKv[key] ?? 0) < KV_MIN_MS) return
    try {
      await kv.put(key, JSON.stringify({ at: snap.at, data: snap.data }), { expirationTtl: 3 * 86400 })
      this.p.lastKv[key] = Date.now()
      this.hour().kvw++
    } catch { /* last good is best effort */ }
  }

  /** The probe does what a viewer does: the board, and one live game if there is one. Same cache, same gate. */
  private async probe(game: string | null) {
    const t0 = Date.now()
    const sb = await this.serve('scoreboard', 'sb:default', `${this.espn}/scoreboard`)
    const events: any[] = sb.snap?.data?.events ?? []
    const live = events.filter((e) => e.state === 'in')
    const gid = game && /^\d{6,12}$/.test(game) ? game : live[0]?.id
    let g: Served | null = null
    if (gid) g = await this.serve('game', `g:${gid}`, `${this.espn}/summary?event=${gid}`)
    const plays: any[] = g?.snap?.data?.plays ?? []
    const newest = plays.length ? plays[plays.length - 1] : null
    const wall = newest?.w ? Date.parse(newest.w) : NaN
    return {
      ok: !!sb.snap,
      board_stale: sb.stale, board_age_s: sb.snap ? Math.round((Date.now() - sb.snap.at) / 1000) : null, board_from: sb.from,
      live_games: live.length, games_on_board: events.length,
      game_id: gid ?? null, game_state: g?.snap?.data?.status?.state ?? null,
      game_ok: g ? !!g.snap : null, game_stale: g ? g.stale : null, game_age_s: g?.snap ? Math.round((Date.now() - g.snap.at) / 1000) : null,
      // Seconds between the newest play happening (ESPN wall clock) and this Worker holding it. Only meaningful for a live game.
      newest_play_lag_s: g?.snap && g.snap.data?.status?.state === 'in' && Number.isFinite(wall) ? Math.round((g.snap.at - wall) / 1000) : null,
      backoff_s: this.backoffLeft(), server_ms: Date.now() - t0,
    }
  }

  private status() {
    const hours = Object.entries(this.p.hours).sort((a, b) => a[0].localeCompare(b[0])).map(([hour, v]) => ({ hour, ...v }))
    const tot = emptyHour()
    for (const v of Object.values(this.p.hours)) for (const k of Object.keys(tot) as (keyof Hour)[]) tot[k] += v[k]
    return {
      ok: true, now: new Date().toISOString(),
      enabled: this.env.LIVE_ENABLED === 'true', kv_bound: !!this.env.LAST_GOOD,
      backoff_s: this.backoffLeft(), backoff_step: this.p.backoffStep,
      last_upstream: this.p.last ? { at: new Date(this.p.last.at).toISOString(), status: this.p.last.status, ms: this.p.last.ms, key: this.p.last.key } : null,
      limits: { min_gap_ms: MIN_GAP_MS, min_key_interval_ms: MIN_KEY_MS, kv_min_interval_ms: KV_MIN_MS, retained_hours: KEEP_HOURS },
      totals: { ...tot, cache_hit_rate: tot.req - tot.disabled > 0 ? Math.round((tot.hit / (tot.req - tot.disabled)) * 1000) / 1000 : null },
      hours,
    }
  }
}

interface Served { snap: Snap | null; stale: boolean; from: string; reason: string; upstreamStatus?: number }
