// Every fetch has a timeout and a typed result. Pages never assume a field exists.
export interface Team { id: number; abbr: string; name: string; logo?: string; score?: number | null }
export interface ScheduleGame {
  id: string; date: string; tipoff_utc: string; state: string; status: string
  period?: number; clock?: string; home: Team; away: Team
}
export interface Schedule { generated_at: string; today_et: string; games: ScheduleGame[] }
export type Line = [number, number, number]
export interface PlayerPred {
  player_id: number; name: string; team_id: number; min_l10?: number; inj?: string | null
  p: Record<string, Partial<Record<'pts' | 'reb' | 'ast', Line>>>
}
export interface GamePred {
  game_id: string; date: string; tipoff_utc: string; home: Team; away: Team
  models: Record<string, { game_version?: string; made_at?: string; trained_through?: string | null; calibration?: unknown }>
  game: Record<string, { home_win_prob: number; home_win_prob_raw?: number; pred_margin: number }>
  players: PlayerPred[]; lock_at?: string | null
}
export interface Limitations {
  generated_at: string; size: Record<string, number | string>
  items: { id: string; title: string; text: string }[]
}
export interface Meta { started_at?: string; schedule_ok?: boolean }

const TIMEOUT_MS = 10000
const cache = new Map<string, Promise<unknown>>()

export function fetchJson<T>(path: string): Promise<T> {
  const hit = cache.get(path)
  if (hit) return hit as Promise<T>
  const p = (async () => {
    const ctl = new AbortController()
    const timer = setTimeout(() => ctl.abort(), TIMEOUT_MS)
    try {
      const r = await fetch(`/data/${path}`, { signal: ctl.signal })
      if (!r.ok) throw new Error(`${path}: HTTP ${r.status}`)
      return (await r.json()) as T
    } finally {
      clearTimeout(timer)
    }
  })()
  p.catch(() => cache.delete(path))
  cache.set(path, p)
  return p
}

export const getSchedule = () => fetchJson<Schedule>('schedule.json')
export const getLimitations = () => fetchJson<Limitations>('limitations.json')
export const getPredictions = (date: string) =>
  fetchJson<{ games: GamePred[] }>(`predictions/${date}.json`).then((d) => d.games ?? [])
export const getEntities = () => fetchJson<{ teams: Record<string, unknown>; players: Record<string, string> }>('entities.json')

/** DNP player ids for a finished game, from the live ledger shard of its month. Missing shard means no DNP info. */
export async function getDnp(date: string): Promise<Set<string>> {
  const m = date.slice(0, 7)
  const d = await fetchJson<{ columns: string[]; rows: unknown[][] }>(`ledger/live/${m}.json`)
  const ix = (c: string) => d.columns.indexOf(c)
  const [g, s, st] = [ix('game_id'), ix('subject_id'), ix('status')]
  const out = new Set<string>()
  for (const r of d.rows) if (r[st] === 'dnp') out.add(`${r[g]}|${r[s]}`)
  return out
}

export const headshot = (id: number) => `https://a.espncdn.com/i/headshots/nba/players/full/${id}.png`

export interface GameRecord { wins: number; losses: number; voids: number; rate: number | null }
export interface Accuracy {
  generated_at: string
  live: { rows: number; models: Record<string, { games?: { record: GameRecord } }> }
  backfilled: { from?: string; to?: string; models: Record<string, { games?: { record: GameRecord } }> }
}
export const getAccuracy = () => fetchJson<Accuracy>('accuracy.json')
export const MIN_CLAIM = 100

export interface LiveEvalBucket { label: string; elapsed_from: number; elapsed_to: number; brier_live: number; brier_pregame_only: number; brier_score_only: number; live_minus_pregame: number; ci95: [number, number] }
export interface LiveEval {
  generated_at: string; sigma_per_sqrt_min: number; model: string
  sample: { games_with_data: number; games_used: number; train_games: number; test_games: number; overtime_games_excluded: number; test_dates: [string, string] | null }
  fetch: { requests: number; seconds: number; max_rate_per_s: number }
  test: { n_games: number; buckets: LiveEvalBucket[]; checkpoints: { label: string; brier_live: number; brier_pregame_only: number }[]; overall: { brier_live: number; brier_pregame_only: number; brier_score_only: number } }
  golden: { margin: number; minutes_left: number; p_pre: number; p: number }[]
  limitations: string[]
}
export const getLiveEval = () => fetchJson<LiveEval>('live_eval.json')
