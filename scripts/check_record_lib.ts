// Checks the browser-side grading and URL state against accuracy.json (built by Python from the same ledger).
// Run: pnpm dlx tsx --tsconfig tsconfig.app.json scripts/check_record_lib.ts
import { readFileSync } from 'node:fs'
import { applyFilters, decode, DEFAULTS, filtersToSearch, parseFilters, tallyBy, type Filters } from '../src/lib/record'

let bad = 0
const ok = (c: boolean, m: string) => { if (!c) { bad++; console.log('FAIL', m) } }
const rd = (p: string) => JSON.parse(readFileSync(`public/data/${p}`, 'utf8'))
const acc = rd('accuracy.json')
const idx = rd('ledger/index.json')

for (const origin of ['live', 'backfilled'] as const) {
  const shards = idx.shards.filter((s: { origin: string }) => s.origin === origin).map((s: { path: string }) => rd(s.path))
  const cols = shards[0].columns
  const raw = shards.flatMap((s: { rows: unknown[][] }) => s.rows)
  for (const tol of ['interval', 'percent'] as const) {
    const rows = decode(cols, raw, acc.tolerances, tol, '', '')
    const t = tallyBy(applyFilters(rows, { ...DEFAULTS, origin, tol }))
    for (const m of ['baseline', 'statistical', 'mlp']) {
      const g = acc[origin].models[m].games.record
      ok(t[m].win.wins === g.wins && t[m].win.losses === g.losses, `${origin} ${m} games ${t[m].win.wins}-${t[m].win.losses} vs ${g.wins}-${g.losses}`)
      for (const s of ['pts', 'reb', 'ast'] as const) {
        const a = acc[origin].models[m].players[s]
        const ref = a.headline_mode === tol ? a.headline : a.secondary
        ok(t[m][s].wins === ref.wins && t[m][s].losses === ref.losses, `${origin} ${m} ${s} ${tol} ${t[m][s].wins}-${t[m][s].losses} vs ${ref.wins}-${ref.losses}`)
      }
      const dnp = acc[origin].models[m].dnp_player_games
      ok(t[m].pts.dnp === dnp, `${origin} ${m} dnp ${t[m].pts.dnp} vs ${dnp}`)
    }
  }
}

// URL round trip, bad values fall back to defaults, defaults leave the address clean.
const f: Filters = { origin: 'backfilled', models: ['mlp', 'statistical'], stat: 'pts', team: '12', from: '2026-11-01', to: '2026-11-30', result: 'loss', tol: 'percent' }
const q = filtersToSearch(f)
ok(JSON.stringify(parseFilters(q)) === JSON.stringify(f), `round trip ${q}`)
ok(filtersToSearch(DEFAULTS) === '', 'defaults give an empty query')
const junk = parseFilters('?origin=x&stat=zz&team=abc&from=nope&model=nope&tol=3')
ok(JSON.stringify(junk) === JSON.stringify(DEFAULTS), 'junk falls back to defaults')
// date range keeps only rows inside it
const rows = decode(idx.columns, rd('ledger/live/2026-12.json').rows, acc.tolerances, 'interval', '2026-12-18', '')
ok(rows.length === 0, 'date filter excludes earlier rows')

console.log(bad ? `${bad} FAILED` : 'record lib ok')
process.exit(bad ? 1 : 0)
