/**
 * Display-time grading. Mirror of pipeline/grading.py, reading the same config/tolerances.json.
 * The ledger stores raw predictions, intervals and actuals. It never stores a result.
 *
 *   interval  win if low <= actual <= high (the interval stored with the prediction)
 *   percent   win if |actual - pred| <= max(floor, pct * pred)
 *   game      win if the picked side wins (pick is home when P(home) >= 0.5)
 * A row with no actual, or an interval mode row with no interval, is a void.
 */

export type Stat = "pts" | "reb" | "ast";
export type Mode = "interval" | "percent";
export type ModeRequest = Mode | "headline" | "secondary";
export type Result = "win" | "loss" | "void";

export interface StatTolerance {
  headline: Mode;
  secondary: Mode;
  percent: { pct: number; floor: number };
}

export interface Tolerances {
  interval_level: number;
  stats: Record<Stat, StatTolerance>;
}

export function resolveMode(cfg: Tolerances, stat: Stat, mode?: ModeRequest): Mode {
  if (mode === undefined || mode === "headline") return cfg.stats[stat].headline;
  if (mode === "secondary") return cfg.stats[stat].secondary;
  return mode;
}

export function percentTolerance(cfg: Tolerances, stat: Stat, pred: number): number {
  const t = cfg.stats[stat].percent;
  return Math.max(t.floor, t.pct * pred);
}

const missing = (x: number | null | undefined): x is null | undefined => x === null || x === undefined || Number.isNaN(x);

export function gradeGame(pHome: number, actualHomeWon: number | null | undefined): Result {
  if (missing(actualHomeWon)) return "void";
  return pHome >= 0.5 === actualHomeWon >= 0.5 ? "win" : "loss";
}

export function gradePlayer(
  cfg: Tolerances,
  stat: Stat,
  pred: number,
  low: number | null | undefined,
  high: number | null | undefined,
  actual: number | null | undefined,
  mode?: ModeRequest,
): Result {
  if (missing(actual)) return "void";
  if (resolveMode(cfg, stat, mode) === "interval") {
    if (missing(low) || missing(high)) return "void";
    return low <= actual && actual <= high ? "win" : "loss";
  }
  return Math.abs(actual - pred) <= percentTolerance(cfg, stat, pred) ? "win" : "loss";
}

export interface WinLoss {
  wins: number;
  losses: number;
  voids: number;
  rate: number | null;
}

export function tally(results: Iterable<Result>): WinLoss {
  let wins = 0;
  let losses = 0;
  let voids = 0;
  for (const r of results) {
    if (r === "win") wins++;
    else if (r === "loss") losses++;
    else voids++;
  }
  return { wins, losses, voids, rate: wins + losses > 0 ? wins / (wins + losses) : null };
}
