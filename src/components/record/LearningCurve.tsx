import { CartesianGrid, Line, LineChart, XAxis, YAxis } from 'recharts'
import { ChartContainer, ChartLegend, ChartLegendContent, ChartTooltip, ChartTooltipContent, type ChartConfig } from '@/components/ui/chart'
import { MODELS, MODEL_SHORT, type LearningCurve } from '@/lib/data'

const COLOR: Record<string, string> = { baseline: 'var(--chart-2)', statistical: 'var(--chart-3)', mlp: 'var(--chart-1)' }
const config: ChartConfig = Object.fromEntries(MODELS.map((m) => [m, { label: MODEL_SHORT[m], color: COLOR[m] }]))

import type { LcMetric } from './LearningTable'
const val = (m: { brier: number; mae: Record<string, number> } | undefined, k: LcMetric) => (m ? (k === 'brier' ? m.brier : m.mae[k]) : undefined)

export function LearningChart({ lc, metric }: { lc: LearningCurve; metric: LcMetric }) {
  const data: Record<string, number | undefined>[] = lc.points.map((p) => ({ months: p.months, games: p.n_train_games, ...Object.fromEntries(MODELS.map((m) => [m, val(p.models[m], metric)])) }))
  const all = data.flatMap((d) => MODELS.map((m) => d[m])).filter((x): x is number => x !== undefined)
  const pad = (Math.max(...all) - Math.min(...all)) * 0.15 || 0.01
  return (
    <ChartContainer config={config} className="aspect-auto h-64 w-full" role="img" aria-label={`Learning curve: ${metric} error against months of training data`}>
      <LineChart data={data} margin={{ left: 0, right: 8, top: 8 }}>
        <CartesianGrid vertical={false} />
        <XAxis dataKey="months" type="number" domain={['dataMin', 'dataMax']} tickFormatter={(v: number) => `${Number(v.toFixed(1))}`} tickLine={false} label={{ value: 'months of training data', position: 'insideBottom', offset: -2, fontSize: 11 }} height={40} />
        <YAxis domain={[Math.min(...all) - pad, Math.max(...all) + pad]} tickFormatter={(v: number) => v.toFixed(metric === 'brier' ? 3 : 2)} width={48} tickLine={false} />
        <ChartTooltip content={<ChartTooltipContent indicator="line" labelFormatter={(_, p) => `${p?.[0]?.payload?.months ?? ''} months, ${p?.[0]?.payload?.games ?? ''} training games`} />} />
        {MODELS.map((id) => <Line key={id} dataKey={id} type="linear" stroke={`var(--color-${id})`} strokeWidth={2} dot={{ r: 3 }} isAnimationActive={false} />)}
        <ChartLegend content={<ChartLegendContent />} />
      </LineChart>
    </ChartContainer>
  )
}

