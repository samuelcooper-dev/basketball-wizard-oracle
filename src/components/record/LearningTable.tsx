import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from '@/components/ui/8bit/table'
import { MODEL_SHORT, type LearningCurve } from '@/lib/data'

export type LcMetric = 'brier' | 'pts' | 'reb' | 'ast'
const val = (m: { brier: number; mae: Record<string, number> } | undefined, k: LcMetric) => (m ? (k === 'brier' ? m.brier : m.mae[k]) : undefined)

/** Gap to the baseline at each size, with the paired SE stored in learning_curve.json. Inside 2 SE is "within noise". */
export function LearningTable({ lc, metric }: { lc: LearningCurve; metric: LcMetric }) {
  return (
    <div className="overflow-x-auto">
      <Table font="normal" aria-label="Learning curve, gap to the baseline">
        <TableHeader>
          <TableRow>
            <TableHead className="px-1">Months (train games)</TableHead>
            <TableHead className="px-1 text-right">Baseline</TableHead>
            {['statistical', 'mlp'].map((m) => <TableHead key={m} className="px-1 text-right">{MODEL_SHORT[m]} (gap)</TableHead>)}
          </TableRow>
        </TableHeader>
        <TableBody>
          {lc.points.map((p) => (
            <TableRow key={p.months}>
              <TableCell className="px-1">{Number(p.months.toFixed(1))} ({p.n_train_games})</TableCell>
              <TableCell className="px-1 text-right tabular-nums">{val(p.models.baseline, metric)?.toFixed(3)}</TableCell>
              {['statistical', 'mlp'].map((m) => {
                const g = p.models[m]?.vs_baseline?.[metric]
                const v = val(p.models[m], metric)
                const label = !g ? 'no SE stored' : Math.abs(g.diff) <= 2 * g.se ? 'within noise' : g.diff < 0 ? 'better' : 'worse'
                return (
                  <TableCell key={m} className="px-1 text-right tabular-nums">
                    <span className="block">{v?.toFixed(3)} <span className="text-xs text-dim">({g ? `${g.diff > 0 ? '+' : ''}${g.diff.toFixed(3)} ± ${g.se.toFixed(3)}` : 'n/a'})</span></span>
                    <span className={`block text-xs ${label === 'within noise' || !g ? 'text-dim' : 'text-gold'}`}>{label}</span>
                  </TableCell>
                )
              })}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}
