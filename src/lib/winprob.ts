// Live win probability. Mirror of pipeline/live_eval.py `win_prob`. Checked against the `golden` cases in live_eval.json.
//   p(home wins) = Phi( margin / (sigma * sqrt(t)) + Phi^-1(p_pre) * sqrt(t / 48) )
// A Brownian motion on the score margin. Not a trained model. Possession, fouls and lineups are not modelled.
export const REG_MIN = 48
const T_FLOOR = 0.1

// Phi via the error function (Abramowitz and Stegun 7.1.26 is too coarse for the tails, so use a series/continued fraction).
function erf(x: number): number {
  const s = x < 0 ? -1 : 1
  const a = Math.abs(x)
  if (a < 2.5) {
    // Maclaurin series
    let term = a
    let sum = a
    for (let n = 1; n < 60; n++) {
      term *= (-a * a) / n
      sum += term / (2 * n + 1)
    }
    return s * (2 / Math.sqrt(Math.PI)) * sum
  }
  // erfc continued fraction for the tail
  let f = 0
  for (let k = 60; k >= 1; k--) f = k / 2 / (a + f)
  const erfc = Math.exp(-a * a) / (Math.sqrt(Math.PI) * (a + f))
  return s * (1 - erfc)
}
export const normCdf = (x: number) => 0.5 * (1 + erf(x / Math.SQRT2))

// Acklam's inverse normal CDF with one Halley refinement step.
export function normInv(p: number): number {
  const a = [-39.69683028665376, 220.9460984245205, -275.9285104469687, 138.357751867269, -30.66479806614716, 2.506628277459239]
  const b = [-54.47609879822406, 161.5858368580409, -155.6989798598866, 66.80131188771972, -13.28068155288572]
  const c = [-0.007784894002430293, -0.3223964580411365, -2.400758277161838, -2.549732539343734, 4.374664141464968, 2.938163982698783]
  const d = [0.007784695709041462, 0.3224671290700398, 2.445134137142996, 3.754408661907416]
  const lo = 0.02425
  let x: number
  if (p < lo) {
    const q = Math.sqrt(-2 * Math.log(p))
    x = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
  } else if (p > 1 - lo) {
    const q = Math.sqrt(-2 * Math.log(1 - p))
    x = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
  } else {
    const q = p - 0.5
    const r = q * q
    x = ((((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q) / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
  }
  const e = normCdf(x) - p
  const u = e * Math.sqrt(2 * Math.PI) * Math.exp((x * x) / 2)
  return x - u / (1 + (x * u) / 2)
}

export function winProb(margin: number, minutesLeft: number, pPre: number, sigma: number): number {
  const pp = Math.min(Math.max(pPre, 0.001), 0.999)
  const t = Math.min(Math.max(minutesLeft, T_FLOOR), REG_MIN)
  const p = normCdf(margin / (sigma * Math.sqrt(t)) + normInv(pp) * Math.sqrt(t / REG_MIN))
  return Math.min(Math.max(p, 0.001), 0.999)
}

/** '7:32' or '39.1' to seconds. NaN when unreadable. */
export function clockSeconds(c: string): number {
  if (!c) return NaN
  if (c.includes(':')) {
    const [m, s] = c.split(':')
    return parseInt(m, 10) * 60 + parseFloat(s)
  }
  return parseFloat(c)
}

/** Minutes played in regulation (0 to 48) and whether the game is in overtime. In overtime `left` is the time left in that period. */
export function gameTime(period: number, clock: string): { elapsed: number; left: number; ot: boolean } {
  const rem = clockSeconds(clock) / 60
  if (!Number.isFinite(rem) || period < 1) return { elapsed: 0, left: REG_MIN, ot: false }
  if (period <= 4) {
    const elapsed = (period - 1) * 12 + (12 - rem)
    return { elapsed, left: REG_MIN - elapsed, ot: false }
  }
  return { elapsed: REG_MIN + (period - 5) * 5 + (5 - rem), left: rem, ot: true }
}

/** Win probability for a game state. Overtime is outside the evaluated range: the model restarts at an even prior. */
export function liveProb(margin: number, period: number, clock: string, pPre: number, sigma: number): { p: number; ot: boolean } {
  const g = gameTime(period, clock)
  return g.ot ? { p: winProb(margin, g.left, 0.5, sigma), ot: true } : { p: winProb(margin, g.left, pPre, sigma), ot: false }
}
