import { useMemo, useState } from 'react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/8bit/alert'
import { Badge } from '@/components/ui/8bit/badge'
import { Button } from '@/components/ui/8bit/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/8bit/card'
import { Skeleton } from '@/components/ui/8bit/skeleton'
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/8bit/table'
import { MODEL_SHORT, MODELS, type Entities, type TolConfig } from '@/lib/data'
import { num } from '@/lib/format'
import { applyFilters, CATEGORIES, decode, rateOf, tallyBy, useLedger, type Filters, type Row } from '@/lib/record'

const PAGE = 10

function Result({ r }: { r: Row['result'] }) {
  if (r === 'win') return <Badge font="normal" className="bg-success text-black">Win</Badge>
  if (r === 'loss') return <Badge font="normal" className="bg-danger text-black">Loss</Badge>
  return <Badge font="normal" variant="secondary">DNP</Badge>
}

function describe(r: Row, ent: Entities | null): { who: string; line: string; actual: string } {
  const t = (id: number) => ent?.teams[String(id)]?.abbr ?? `#${id}`
  if (r.kind === 'game') {
    const pick = r.pred >= 0.5 ? t(r.team) : t(r.opp)
    return { who: `${t(r.team)} vs ${t(r.opp)}`, line: `Pick ${pick} (${Math.round(Math.max(r.pred, 1 - r.pred) * 100)}%)`, actual: r.actual === null ? 'n/a' : `${r.actual >= 0.5 ? t(r.team) : t(r.opp)} won` }
  }
  const name = ent?.players[String(r.subject)] ?? `Player ${r.subject}`
  const band = r.low !== null && r.high !== null ? ` (${num(r.low)} to ${num(r.high)})` : ''
  return { who: `${name} · ${t(r.team)}`, line: `${r.stat.toUpperCase()} ${num(r.pred)}${band}`, actual: r.actual === null ? 'DNP' : num(r.actual) }
}

interface Props { f: Filters; cfg: TolConfig; entities: Entities | null; minClaim: number }

/** Grades ledger rows in the browser from the stored prediction, interval and actual. Nothing graded is stored. */
export default function Explorer({ f, cfg, entities, minClaim }: Props) {
  const led = useLedger(f.origin, f.from, f.to)
  const [shown, setShown] = useState(PAGE)
  const rows = useMemo(() => (led.status === 'ok' ? decode(led.cols, led.raw, cfg, f.tol, f.from, f.to) : []), [led, cfg, f.tol, f.from, f.to])
  const kept = useMemo(() => applyFilters(rows, f), [rows, f])
  const tallies = useMemo(() => tallyBy(kept), [kept])
  const list = useMemo(() => {
    const l = kept.filter((r) => f.result === 'all' || r.result === f.result)
    return l.sort((a, b) => (a.date === b.date ? a.game_id.localeCompare(b.game_id) : b.date < a.date ? -1 : 1))
  }, [kept, f.result])
  const cats = CATEGORIES.filter((c) => f.stat === 'all' || f.stat === c.id)
  const models = MODELS.filter((m) => f.models.includes(m))

  return (
    <Card font="normal" className="min-w-0" aria-label="Filtered record">
      <CardHeader font="normal" className="min-w-0">
        <CardTitle><h2 className="font-heading text-xs text-gold">{f.origin === 'live' ? 'Live ledger' : 'Backfilled ledger (backtest)'}, filtered</h2></CardTitle>
        <p className="text-xs text-dim">
          Graded here from the stored predictions and actuals under the {f.tol} rule. The filters above are in the page address, so you can share this view.
          {f.origin === 'backfilled' && ' The backfilled rows are a walk-forward replay, not a live record.'}
        </p>
      </CardHeader>
      <CardContent font="normal" className="min-w-0 space-y-4">
        {led.status === 'loading' && <Skeleton className="h-40 w-full" />}
        {led.status === 'error' && <Alert variant="destructive"><AlertTitle>Could not load the ledger</AlertTitle><AlertDescription>{led.error}. The headline numbers above still come from accuracy.json.</AlertDescription></Alert>}
        {led.status === 'ok' && (
          <>
            {kept.length === 0 ? (
              <p className="text-sm text-dim" role="status">No graded rows match these filters in {f.origin === 'live' ? 'the live ledger' : 'the backfilled ledger'}. Widen the date range or the stat.</p>
            ) : (
              <div className="overflow-x-auto">
                <Table font="normal" aria-label="Record per model for the current filters">
                  <TableHeader>
                    <TableRow>
                      <TableHead className="px-1">Model</TableHead>
                      {cats.map((c) => <TableHead key={c.id} className="px-1 text-right">{c.label}</TableHead>)}
                    </TableRow>
                  </TableHeader>
                  <TableBody>
                    {models.map((m) => (
                      <TableRow key={m}>
                        <TableCell className="px-1 font-semibold">{MODEL_SHORT[m]}</TableCell>
                        {cats.map((c) => {
                          const t = tallies[m]?.[c.id]
                          const n = t ? t.wins + t.losses : 0
                          const r = t ? rateOf(t) : null
                          return (
                            <TableCell key={c.id} className="px-1 text-right tabular-nums">
                              <span className="block font-semibold">{r === null ? 'n/a' : `${(r * 100).toFixed(1)}%`}</span>
                              <span className="block text-xs text-dim">{t ? `${t.wins}W ${t.losses}L ${t.dnp} DNP` : 'none'}</span>
                              {n > 0 && n < minClaim && <span className="block text-xs text-gold">n={n}, under {minClaim}</span>}
                            </TableCell>
                          )
                        })}
                      </TableRow>
                    ))}
                  </TableBody>
                </Table>
              </div>
            )}
            <p className="text-xs text-dim">
              No winner is named from these rates. Under {minClaim} graded predictions a rate is a sketch, and in interval mode the player rate is coverage, not skill. Result filter only narrows the list below; the table counts every result so a Wins filter cannot fake a perfect record.
            </p>
            <div>
              <h3 className="mb-2 font-heading text-xs text-purple-light">Results ({list.length.toLocaleString()}, newest first)</h3>
              {list.length === 0 ? <p className="text-sm text-dim">Nothing to list for this result filter.</p> : (
                <div className="overflow-x-auto">
                  <Table font="normal" aria-label="Individual results">
                    <TableHeader>
                      <TableRow>
                        <TableHead className="px-1">Date</TableHead><TableHead className="px-1">Model</TableHead><TableHead className="px-1">Subject</TableHead>
                        <TableHead className="px-1">Prediction</TableHead><TableHead className="px-1">Actual</TableHead><TableHead className="px-1">Result</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {list.slice(0, shown).map((r, i) => {
                        const d = describe(r, entities)
                        return (
                          <TableRow key={`${r.game_id}-${r.subject}-${r.stat}-${r.model}-${i}`}>
                            <TableCell className="px-1 whitespace-nowrap">{r.date}</TableCell>
                            <TableCell className="px-1">{MODEL_SHORT[r.model] ?? r.model}</TableCell>
                            <TableCell className="px-1">{d.who}</TableCell>
                            <TableCell className="px-1 whitespace-nowrap">{d.line}</TableCell>
                            <TableCell className="px-1 whitespace-nowrap">{d.actual}</TableCell>
                            <TableCell className="px-1"><Result r={r.result} /></TableCell>
                          </TableRow>
                        )
                      })}
                    </TableBody>
                  </Table>
                </div>
              )}
              {list.length > shown && (
                <Button type="button" size="sm" font="normal" variant="outline" className="mt-2" onClick={() => setShown(shown + PAGE * 2)}>Show more ({list.length - shown} left)</Button>
              )}
            </div>
          </>
        )}
      </CardContent>
    </Card>
  )
}
