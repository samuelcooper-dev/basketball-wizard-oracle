import type { Bands } from '@/lib/data'

/** Windows with fewer games than this are not drawn: their bands are so wide they flatten everything else. */
export const MIN_WINDOW_GAMES = 20
export const enough = (b: Bands, metric: string, i: number) => (b.n_games[metric]?.[i] ?? 0) >= MIN_WINDOW_GAMES

/** Share of windows whose paired band excludes 0, from the data. */
export function noiseSummary(bands: Bands, metric: string, model: string): { clear: number; total: number; better: number } {
  const g = bands.metrics[metric]?.vs_baseline[model]
  if (!g) return { clear: 0, total: 0, better: 0 }
  let clear = 0, total = 0, better = 0
  g.within_noise.forEach((w, i) => {
    if (w === null || !enough(bands, metric, i)) return
    total++
    if (!w) { clear++; if ((g.diff[i] ?? 0) < 0) better++ }
  })
  return { clear, total, better }
}
