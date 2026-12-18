import { Area, CartesianGrid, ComposedChart, Line, ReferenceLine, XAxis, YAxis } from 'recharts'
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { MODELS, MODEL_SHORT, type Bands } from '@/lib/data'
import { enough } from './bandsLib'

const COLOR: Record<string, string> = { baseline: 'var(--chart-2)', statistical: 'var(--chart-3)', mlp: 'var(--chart-1)' }
const config: ChartConfig = Object.fromEntries(MODELS.map((m) => [m, { label: MODEL_SHORT[m], color: COLOR[m] }]))
const gapConfig: ChartConfig = { statistical: config.statistical, mlp: config.mlp }

/** Windows with fewer games than this are not drawn: their bands are so wide they flatten everything else. */
const short = (d: string) => d.slice(5)
const dec = (n: number) => (n < 1 ? 3 : 2)

/** Rolling value per model with its 95% game-clustered bootstrap band. */
export function ValueChart({ bands, metric }: { bands: Bands; metric: string }) {
  const m = bands.metrics[metric]
  if (!m) return <p className="text-sm text-dim">No data for this metric.</p>
  const data = bands.dates.map((date, i) => {
    const row: Record<string, unknown> = { date }
    if (!enough(bands, metric, i)) return row
    for (const id of MODELS) {
      const s = m.models[id]
      if (!s || s.value[i] === null) continue
      row[id] = s.value[i]
      row[`${id}_band`] = [s.lo[i], s.hi[i]]
    }
    return row
  })
  const all = MODELS.flatMap((id) => [...(m.models[id]?.lo ?? []), ...(m.models[id]?.hi ?? [])].filter((_, k) => enough(bands, metric, k % bands.dates.length))).filter((x): x is number => x !== null)
  const lo = Math.min(...all), hi = Math.max(...all)
  return (
    <ChartContainer config={config} className="aspect-auto h-72 w-full" role="img" aria-label={`Rolling ${metric} for each model with 95 percent bands`}>
      <ComposedChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="date" tickFormatter={short} minTickGap={32} tickLine={false} />
        <YAxis domain={[Math.floor(lo * 20) / 20, Math.ceil(hi * 20) / 20]} tickFormatter={(v: number) => v.toFixed(dec(hi))} width={44} tickLine={false} />
        <ChartTooltip content={<ChartTooltipContent indicator="line" hideIndicator={false} formatter={(v, name) => (Array.isArray(v) ? null : <span>{MODEL_SHORT[String(name)] ?? name}: {Number(v).toFixed(3)}</span>)} />} />
        {MODELS.map((id) => (
          <Area key={`${id}b`} dataKey={`${id}_band`} type="monotone" stroke="none" fill={`var(--color-${id})`} fillOpacity={0.14} isAnimationActive={false} legendType="none" tooltipType="none" />
        ))}
        {MODELS.map((id) => (
          <Line key={id} dataKey={id} type="monotone" stroke={`var(--color-${id})`} strokeWidth={2} dot={false} isAnimationActive={false} />
        ))}
        <ChartLegend content={<ChartLegendContent />} />
      </ComposedChart>
    </ChartContainer>
  )
}

/** Gap to the baseline with its paired band. Below zero means better than the baseline. A band across zero is within noise. */
export function GapChart({ bands, metric }: { bands: Bands; metric: string }) {
  const m = bands.metrics[metric]
  if (!m) return null
  const data = bands.dates.map((date, i) => {
    const row: Record<string, unknown> = { date }
    if (!enough(bands, metric, i)) return row
    for (const id of ['statistical', 'mlp']) {
      const g = m.vs_baseline[id]
      if (!g || g.diff[i] === null) continue
      row[id] = g.diff[i]
      row[`${id}_band`] = [g.lo[i], g.hi[i]]
    }
    return row
  })
  return (
    <ChartContainer config={gapConfig} className="aspect-auto h-64 w-full" role="img" aria-label={`Gap to the baseline for ${metric}, with paired 95 percent bands`}>
      <ComposedChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="date" tickFormatter={short} minTickGap={32} tickLine={false} />
        <YAxis tickFormatter={(v: number) => v.toFixed(2)} width={44} tickLine={false} />
        <ReferenceLine y={0} stroke="var(--gold)" strokeDasharray="4 3" label={{ value: 'baseline', fill: 'var(--gold)', fontSize: 11, position: 'insideTopRight' }} />
        <ChartTooltip content={<ChartTooltipContent indicator="line" formatter={(v, name) => (Array.isArray(v) ? null : <span>{MODEL_SHORT[String(name)] ?? name}: {Number(v).toFixed(3)}</span>)} />} />
        {['statistical', 'mlp'].map((id) => <Area key={`${id}b`} dataKey={`${id}_band`} type="monotone" stroke="none" fill={`var(--color-${id})`} fillOpacity={0.16} isAnimationActive={false} legendType="none" tooltipType="none" />)}
        {['statistical', 'mlp'].map((id) => <Line key={id} dataKey={id} type="monotone" stroke={`var(--color-${id})`} strokeWidth={2} dot={false} isAnimationActive={false} />)}
        <ChartLegend content={<ChartLegendContent />} />
      </ComposedChart>
    </ChartContainer>
  )
}

