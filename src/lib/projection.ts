// Live player projection. A HEURISTIC, not a trained model, and not evaluated.
//   rate0     = pre-game prediction / minutes forecast
//   rate_now  = (PSEUDO_MIN * rate0 + stat so far) / (PSEUDO_MIN + minutes played)
//   pace      = stat so far + rate_now * remaining minutes
//   remaining = min(max(forecast minutes - minutes played, 0), game minutes left)
// The prior counts as PSEUDO_MIN minutes of play, so early in the game the pace stays near the pre-game number.
// The minutes forecast is the player's last-10 average minutes, because the stored pre-game record keeps no minutes forecast.
export const PSEUDO_MIN = 12

export interface ProjectionIn { pred: number; lo: number; hi: number; predMin: number; sofar: number; minPlayed: number; gameMinLeft: number }
export interface ProjectionOut { pred: number; lo: number; hi: number; sofar: number; pace: number }

export function project(i: ProjectionIn): ProjectionOut {
  const rate0 = i.predMin > 0 ? i.pred / i.predMin : 0
  const rate = (PSEUDO_MIN * rate0 + i.sofar) / (PSEUDO_MIN + Math.max(i.minPlayed, 0))
  const remaining = Math.min(Math.max(i.predMin - i.minPlayed, 0), Math.max(i.gameMinLeft, 0))
  return { pred: i.pred, lo: i.lo, hi: i.hi, sofar: i.sofar, pace: i.sofar + rate * remaining }
}
