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

// ---- Phase 4: Oracle's Record and Versus
export const MODELS = ['baseline', 'statistical', 'mlp'] as const
export type ModelId = (typeof MODELS)[number]
export const MODEL_LABEL: Record<string, string> = { baseline: 'Baseline (Elo / season average)', statistical: 'Statistical', mlp: 'Neural net (MLP)' }
export const MODEL_SHORT: Record<string, string> = { baseline: 'Baseline', statistical: 'Statistical', mlp: 'MLP' }

export interface TolConfig { interval_level: number; stats: Record<'pts' | 'reb' | 'ast', { headline: 'interval' | 'percent'; secondary: 'interval' | 'percent'; percent: { pct: number; floor: number } }> }
export interface AccWinLoss { wins: number; losses: number; voids: number; rate: number | null }
export interface AccPlayerStat { headline_mode: string; secondary_mode: string; headline: AccWinLoss; secondary: AccWinLoss; mae?: number; coverage?: number }
export interface AccModel { games?: { record: AccWinLoss; brier?: number }; players?: Record<string, AccPlayerStat>; dnp_player_games?: number }
export interface AccuracyFull {
  generated_at: string; tolerances: TolConfig
  live: { rows: number; from?: string | null; to?: string | null; models: Record<string, AccModel> }
  backfilled: { rows: number; from?: string | null; to?: string | null; models: Record<string, AccModel> }
}
export const getAccuracyFull = () => fetchJson<AccuracyFull>('accuracy.json')

export interface Gap { n?: number; diff: number | null; se: number | null }
export interface MetricSummary {
  n: number; values: Record<string, number>; leader?: string; label?: string
  vs_baseline?: Record<string, Gap>; skill_vs_baseline?: Record<string, number>; target?: number; note?: string
}
export interface BandMetric {
  models: Record<string, { value: (number | null)[]; lo: (number | null)[]; hi: (number | null)[] }>
  vs_baseline: Record<string, { diff: (number | null)[]; lo: (number | null)[]; hi: (number | null)[]; within_noise: (boolean | null)[] }>
}
export interface Bands {
  bootstrap: { resamples: number; seed: number; level: number; unit: string; window_dates: number }
  dates: string[]; n_games: Record<string, number[]>; metrics: Record<string, BandMetric>
}
export interface CalBin { lo: number; hi: number; n: number; mean_pred: number; home_win_rate: number }
export interface VersusOrigin {
  models: string[]; n_games: number; n_player_lines: number; n_dnp_player_games: number; from?: string; to?: string
  summary: { min_graded_for_claim: number; metrics: Record<string, MetricSummary>; headline: string } | null
  calibration: Record<string, { bins: CalBin[] }>
  bands?: Bands
}
export interface Versus { generated_at: string; min_graded_for_claim: number; live: VersusOrigin; backfilled: VersusOrigin }
export const getVersus = () => fetchJson<Versus>('versus.json')

export interface Reliab { lo: number; hi: number; n: number; mean_conf: number; hit_rate: number; pooled?: boolean }
export interface CalibrationFile {
  generated_at: string; window_from: string; method: string; note: string
  models: Record<string, { n_games: number; raw: { brier: number; reliability: Reliab[] }; platt: { brier: number; reliability: Reliab[] } }>
}
export const getCalibration = () => fetchJson<CalibrationFile>('calibration.json')

export interface LcModel { brier: number; mae: Record<string, number>; se?: Record<string, number>; vs_baseline?: Record<string, { diff: number; se: number }> }
export interface LearningCurve {
  generated_at: string; unit: string; note: string; test: { from: string; to: string; n_games: number; n_player_rows: number }
  points: { months: number; n_train_games: number; n_train_player_rows: number; models: Record<string, LcModel> }[]
}
export const getLearningCurve = () => fetchJson<LearningCurve>('learning_curve.json')

export interface Entities { teams: Record<string, { abbr: string; name?: string }>; players: Record<string, string> }
export const getEntitiesFull = () => fetchJson<Entities>('entities.json')

export interface LimItem { id: string; title: string; text: string }
export interface LimitationsFull { generated_at: string; size: Record<string, number | string>; items: LimItem[] }
export const getLimitationsFull = () => fetchJson<LimitationsFull>('limitations.json')

export interface LedgerShardInfo { origin: string; month: string; rows: number; path: string }
export interface LedgerIndex { columns: string[]; shards: LedgerShardInfo[] }
export const getLedgerIndex = () => fetchJson<LedgerIndex>('ledger/index.json')
export const getShard = (path: string) => fetchJson<{ columns: string[]; rows: unknown[][] }>(path)
