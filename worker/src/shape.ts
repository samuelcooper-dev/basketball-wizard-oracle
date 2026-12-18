// Trims ESPN payloads to the fields the site reads. Every access is defensive: ESPN is unofficial and can change.
/* eslint-disable @typescript-eslint/no-explicit-any */
type J = any

const num = (v: unknown, d = 0): number => {
  const n = typeof v === 'number' ? v : parseFloat(String(v))
  return Number.isFinite(n) ? n : d
}
const str = (v: unknown): string => (typeof v === 'string' ? v : v == null ? '' : String(v))

function team(c: J) {
  const t = c?.team ?? {}
  return { id: num(t.id), abbr: str(t.abbreviation), name: str(t.displayName), logo: str(t.logo), score: num(c?.score) }
}

export function shapeScoreboard(raw: J) {
  const events = (Array.isArray(raw?.events) ? raw.events : []).map((e: J) => {
    const comp = e?.competitions?.[0] ?? {}
    const cs: J[] = Array.isArray(comp.competitors) ? comp.competitors : []
    const home = cs.find((c) => c?.homeAway === 'home')
    const away = cs.find((c) => c?.homeAway === 'away')
    const st = e?.status ?? comp?.status ?? {}
    return {
      id: str(e?.id), start: str(e?.date), state: str(st?.type?.state), name: str(st?.type?.name),
      detail: str(st?.type?.shortDetail), period: num(st?.period), clock: str(st?.displayClock),
      home: team(home), away: team(away),
    }
  })
  return { date: str(raw?.day?.date), events }
}

const STAT_KEYS = ['MIN', 'PTS', 'REB', 'AST', 'STL', 'BLK', 'TO', 'PF', 'FG', '3PT', 'FT', '+/-']

export function shapeSummary(raw: J) {
  const comp = raw?.header?.competitions?.[0] ?? {}
  const cs: J[] = Array.isArray(comp.competitors) ? comp.competitors : []
  const homeC = cs.find((c) => c?.homeAway === 'home')
  const awayC = cs.find((c) => c?.homeAway === 'away')
  const home = team(homeC)
  const away = team(awayC)
  const st = comp?.status?.type ?? {}

  const plays = (Array.isArray(raw?.plays) ? raw.plays : []).map((p: J) => {
    const cx = num(p?.coordinate?.x, -1e9)
    const cy = num(p?.coordinate?.y, -1e9)
    const ok = Math.abs(cx) < 1000 && Math.abs(cy) < 1000
    return {
      n: num(p?.sequenceNumber), p: num(p?.period?.number), c: str(p?.clock?.displayValue), tm: num(p?.team?.id),
      ty: str(p?.type?.text), tx: str(p?.text), hs: num(p?.homeScore), as: num(p?.awayScore),
      sc: !!p?.scoringPlay, sv: num(p?.scoreValue), w: str(p?.wallclock),
      x: ok ? cx : null, y: ok ? cy : null, sh: !!p?.shootingPlay, pa: num(p?.pointsAttempted),
      a: (Array.isArray(p?.participants) ? p.participants : []).map((q: J) => num(q?.athlete?.id)).filter((x: number) => x > 0),
    }
  })
  plays.sort((a: J, b: J) => a.n - b.n)
  const last = plays[plays.length - 1]

  const box: Record<'home' | 'away', J[]> = { home: [], away: [] }
  for (const grp of Array.isArray(raw?.boxscore?.players) ? raw.boxscore.players : []) {
    const side: 'home' | 'away' | null = num(grp?.team?.id) === home.id ? 'home' : num(grp?.team?.id) === away.id ? 'away' : null
    if (!side) continue
    const block = grp?.statistics?.[0]
    const names: string[] = Array.isArray(block?.names) ? block.names : []
    for (const a of Array.isArray(block?.athletes) ? block.athletes : []) {
      const s: Record<string, string> = {}
      names.forEach((n, i) => { if (STAT_KEYS.includes(n)) s[n] = str(a?.stats?.[i]) })
      box[side].push({
        id: num(a?.athlete?.id), name: str(a?.athlete?.shortName || a?.athlete?.displayName),
        pos: str(a?.athlete?.position?.abbreviation), starter: !!a?.starter, dnp: !!a?.didNotPlay, stats: s,
      })
    }
  }

  return {
    id: str(raw?.header?.id),
    status: {
      state: str(st.state), name: str(st.name), detail: str(st.shortDetail || st.detail),
      period: last?.p ?? 0, clock: last?.c ?? '', lastType: last?.ty ?? '',
    },
    home, away, plays, box,
    shot_chart: plays.some((p: J) => p.x !== null),
  }
}

/** Seconds of cache life for a shaped game snapshot. Slower at halftime, in timeouts, and once the game is over. */
export function gameTtlMs(s: ReturnType<typeof shapeSummary>): number {
  const st = s.status
  if (st.state === 'post') return 600_000
  if (st.state === 'pre') return 60_000
  if (st.name === 'STATUS_HALFTIME' || /halftime|end of/i.test(st.detail)) return 60_000
  if (/timeout/i.test(st.lastType)) return 30_000
  return 15_000
}

export function scoreboardTtlMs(s: ReturnType<typeof shapeScoreboard>): number {
  if (s.events.some((e: J) => e.state === 'in')) return 15_000
  if (s.events.some((e: J) => e.state === 'pre')) return 60_000
  return 600_000
}
