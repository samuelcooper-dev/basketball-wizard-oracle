import { useEffect, useState } from 'react'
import { getLedgerIndex, getShard, MODELS, type TolConfig } from '@/lib/data'
import { gradeGame, gradePlayer, type Mode, type Result, type Stat } from '@/lib/grading'

export type Origin = 'live' | 'backfilled'
export type StatFilter = 'all' | 'win' | Stat
export type ResultFilter = 'all' | 'win' | 'loss' | 'dnp'

export interface Filters {
  origin: Origin; models: string[]; stat: StatFilter; team: string; from: string; to: string; result: ResultFilter; tol: Mode
}
export const DEFAULTS: Filters = { origin: 'live', models: [...MODELS], stat: 'all', team: 'all', from: '', to: '', result: 'all', tol: 'interval' }

const oneOf = <T extends string>(v: string | null, ok: readonly T[], d: T): T => (v && (ok as readonly string[]).includes(v) ? (v as T) : d)
const isDate = (v: string | null) => (v && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : '')

export function parseFilters(search: string): Filters {
  const q = new URLSearchParams(search)
  const m = q.get('model')
  const models = m ? m.split(',').filter((x) => (MODELS as readonly string[]).includes(x)) : []
  const team = q.get('team')
  return {
    origin: oneOf(q.get('origin'), ['live', 'backfilled'] as const, DEFAULTS.origin),
    models: models.length ? models : [...MODELS],
    stat: oneOf(q.get('stat'), ['all', 'win', 'pts', 'reb', 'ast'] as const, 'all'),
    team: team && /^\d+$/.test(team) ? team : 'all',
    from: isDate(q.get('from')), to: isDate(q.get('to')),
    result: oneOf(q.get('result'), ['all', 'win', 'loss', 'dnp'] as const, 'all'),
    tol: oneOf(q.get('tol'), ['interval', 'percent'] as const, 'interval'),
  }
}

/** Only non-default values go in the URL, so a shared link stays short and a bare /record is the default view. */
export function filtersToSearch(f: Filters): string {
  const q = new URLSearchParams()
  if (f.origin !== DEFAULTS.origin) q.set('origin', f.origin)
  if (f.models.length !== MODELS.length) q.set('model', f.models.join(','))
  if (f.stat !== 'all') q.set('stat', f.stat)
  if (f.team !== 'all') q.set('team', f.team)
  if (f.from) q.set('from', f.from)
  if (f.to) q.set('to', f.to)
  if (f.result !== 'all') q.set('result', f.result)
  if (f.tol !== 'interval') q.set('tol', f.tol)
  const s = q.toString()
  return s ? `?${s}` : ''
}

/** Query string state shared through the URL (replaceState, so Back is not flooded by every click). */
export function useQueryState(): [string, (s: string) => void] {
  const [search, setSearch] = useState(window.location.search)
  useEffect(() => {
    const on = () => setSearch(window.location.search)
    window.addEventListener('popstate', on)
    return () => window.removeEventListener('popstate', on)
  }, [])
  const set = (s: string) => {
    window.history.replaceState({}, '', `${window.location.pathname}${s}`)
    setSearch(s)
  }
  return [search, set]
}

export interface Row {
  date: string; game_id: string; kind: 'game' | 'player'; stat: string; subject: number; team: number; opp: number
  model: string; version: string; pred: number; low: number | null; high: number | null; actual: number | null
  status: string | null; result: Result | 'dnp' | 'pending'
}

export interface Tally { wins: number; losses: number; dnp: number }
export const emptyTally = (): Tally => ({ wins: 0, losses: 0, dnp: 0 })
export const rateOf = (t: Tally) => (t.wins + t.losses > 0 ? t.wins / (t.wins + t.losses) : null)

/** Grade one raw ledger row at display time. Games with no actual are pending, players with no actual are DNP voids. */
export function gradeRow(cfg: TolConfig, r: Omit<Row, 'result'>, tol: Mode): Row['result'] {
  if (r.kind === 'game') return r.actual === null ? 'pending' : gradeGame(r.pred, r.actual)
  if (r.actual === null || r.status === 'dnp') return 'dnp'
  const res = gradePlayer(cfg, r.stat as Stat, r.pred, r.low, r.high, r.actual, tol)
  return res === 'void' ? 'dnp' : res
}

export function decode(cols: string[], raw: unknown[][], cfg: TolConfig, tol: Mode, from: string, to: string): Row[] {
  const ix = (c: string) => cols.indexOf(c)
  const I = { date: ix('date'), gid: ix('game_id'), kind: ix('kind'), stat: ix('stat'), sub: ix('subject_id'), team: ix('team_id'), opp: ix('opp_id'),
    model: ix('model'), ver: ix('model_version'), pred: ix('pred'), low: ix('low'), high: ix('high'), actual: ix('actual'), status: ix('status') }
  const out: Row[] = []
  for (const x of raw) {
    const date = String(x[I.date])
    if ((from && date < from) || (to && date > to)) continue
    const base = {
      date, game_id: String(x[I.gid]), kind: x[I.kind] as 'game' | 'player', stat: String(x[I.stat]), subject: Number(x[I.sub]), team: Number(x[I.team]), opp: Number(x[I.opp]),
      model: String(x[I.model]), version: String(x[I.ver]), pred: Number(x[I.pred]),
      low: x[I.low] === null ? null : Number(x[I.low]), high: x[I.high] === null ? null : Number(x[I.high]),
      actual: x[I.actual] === null || x[I.actual] === undefined ? null : Number(x[I.actual]),
      status: x[I.status] === undefined ? null : (x[I.status] as string | null),
    }
    out.push({ ...base, result: gradeRow(cfg, base, tol) })
  }
  return out
}

export function applyFilters(rows: Row[], f: Filters): Row[] {
  return rows.filter((r) => {
    if (!f.models.includes(r.model)) return false
    if (f.stat !== 'all' && r.stat !== f.stat) return false
    if (f.team !== 'all' && String(r.team) !== f.team && !(r.kind === 'game' && String(r.opp) === f.team)) return false
    return r.result !== 'pending'
  })
}

export type Category = 'win' | Stat
export const CATEGORIES: { id: Category; label: string }[] = [
  { id: 'win', label: 'Game picks' }, { id: 'pts', label: 'Points' }, { id: 'reb', label: 'Rebounds' }, { id: 'ast', label: 'Assists' },
]

export function tallyBy(rows: Row[]): Record<string, Record<Category, Tally>> {
  const out: Record<string, Record<Category, Tally>> = {}
  for (const r of rows) {
    const m = (out[r.model] ??= { win: emptyTally(), pts: emptyTally(), reb: emptyTally(), ast: emptyTally() })
    const t = m[(r.kind === 'game' ? 'win' : (r.stat as Stat))]
    if (!t) continue
    if (r.result === 'win') t.wins++
    else if (r.result === 'loss') t.losses++
    else if (r.result === 'dnp') t.dnp++
  }
  return out
}

export type LedgerState = { status: 'loading' } | { status: 'error'; error: string } | { status: 'ok'; cols: string[]; raw: unknown[][]; months: string[] }

/** Loads only the monthly shards that overlap the date range for one origin. */
export function useLedger(origin: Origin, from: string, to: string): LedgerState {
  const [st, setSt] = useState<LedgerState>({ status: 'loading' })
  useEffect(() => {
    let live = true
    setSt({ status: 'loading' })
    ;(async () => {
      const idx = await getLedgerIndex()
      const shards = idx.shards.filter((s) => s.origin === origin && (!from || s.month >= from.slice(0, 7)) && (!to || s.month <= to.slice(0, 7)))
      const parts = await Promise.all(shards.map((s) => getShard(s.path)))
      const cols = parts[0]?.columns ?? idx.columns
      return { cols, raw: parts.flatMap((p) => p.rows), months: shards.map((s) => s.month) }
    })().then(
      (d) => live && setSt({ status: 'ok', ...d }),
      (e: unknown) => live && setSt({ status: 'error', error: e instanceof Error ? e.message : 'failed' }),
    )
    return () => { live = false }
  }, [origin, from, to])
  return st
}
