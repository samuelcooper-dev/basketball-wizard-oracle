import { CartesianGrid, ComposedChart, Line, ReferenceArea, ReferenceLine, XAxis, YAxis } from 'recharts'
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { MODEL_SHORT, type CalibrationFile, type Reliab } from '@/lib/data'

const config: ChartConfig = { raw: { label: 'Before scaling', color: 'var(--dim)' }, platt: { label: 'Shipped (Platt scaled)', color: 'var(--chart-3)' } }

const pooled = (r: Reliab[]) => r.find((x) => x.pooled)
const pctn = (x: number) => `${(x * 100).toFixed(1)}%`

/** Reliability of the picked side: confidence on x, how often that side won on y. A perfect model sits on the diagonal. */
export default function CalibrationChart({ cal, model }: { cal: CalibrationFile; model: string }) {
  const c = cal.models[model]
  if (!c) return null
  const rows = (rel: Reliab[]) => rel.filter((r) => !r.pooled && r.n > 0)
  const data = [...rows(c.raw.reliability).map((r) => ({ x: r.mean_conf, raw: r.hit_rate, n: r.n })), ...rows(c.platt.reliability).map((r) => ({ x: r.mean_conf, platt: r.hit_rate, n: r.n }))]
  const pr = pooled(c.raw.reliability), pp = pooled(c.platt.reliability)
  return (
    <figure className="space-y-2">
      <figcaption className="font-heading text-xs text-purple-light">{MODEL_SHORT[model]} <span className="font-sans text-dim">({c.n_games} games)</span></figcaption>
      <ChartContainer config={config} className="aspect-auto h-56 w-full" role="img" aria-label={`Calibration of ${MODEL_SHORT[model]}: picked-side win rate against stated confidence`}>
        <ComposedChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
          <CartesianGrid />
          <XAxis dataKey="x" type="number" domain={[0.5, 1]} ticks={[0.5, 0.6, 0.7, 0.8, 0.9, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}`} tickLine={false} label={{ value: 'stated confidence %', position: 'insideBottom', offset: -2, fontSize: 11 }} height={40} />
          <YAxis type="number" domain={[0.3, 1]} ticks={[0.4, 0.6, 0.8, 1]} tickFormatter={(v: number) => `${Math.round(v * 100)}`} width={32} tickLine={false} />
          <ReferenceArea x1={0.7} x2={0.9} fill="var(--danger)" fillOpacity={0.1} />
          <ReferenceLine segment={[{ x: 0.5, y: 0.5 }, { x: 1, y: 1 }]} stroke="var(--gold)" strokeDasharray="4 3" />
          <ChartTooltip content={<ChartTooltipContent hideLabel formatter={(v, name, item) => <span>{String(config[String(name)]?.label ?? name)}: {pctn(Number(v))} won of {(item.payload as { n: number }).n} games</span>} />} />
          <Line dataKey="raw" stroke="var(--color-raw)" strokeWidth={2} connectNulls dot={{ r: 3 }} isAnimationActive={false} />
          <Line dataKey="platt" stroke="var(--color-platt)" strokeWidth={2} connectNulls dot={{ r: 3 }} isAnimationActive={false} />
          <ChartLegend content={<ChartLegendContent />} />
        </ComposedChart>
      </ChartContainer>
      <p className="text-xs text-dim">
        {pr && pp ? `At 70 to 90% stated confidence: before scaling the pick won ${pctn(pr.hit_rate)} of ${pr.n} games against ${pctn(pr.mean_conf)} claimed; as shipped, ${pctn(pp.hit_rate)} of ${pp.n} against ${pctn(pp.mean_conf)} claimed.` : 'No 70 to 90% bin.'}
      </p>
    </figure>
  )
}
