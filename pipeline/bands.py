"""Uncertainty bands for the rolling Versus series.

For every date, the rolling window is the same one `aggregates.series` uses (the last `rolling_days` dates that had
games). Inside that window, whole games are resampled with replacement (a game-clustered bootstrap, the same idea as
the ablation), and the metric is recomputed for every model on the same resample. So:
  * each model's rolling metric gets a 95% percentile band, and
  * each model's gap to the baseline gets a paired 95% band from the same resamples.
A gap whose band contains 0 is labelled "within noise" by the page. Nothing here is typed by hand: the page reads it.
Brier is one value per game. Points, rebounds and assists errors are one value per player line, grouped by game.
Only rows that every model predicted are used (common rows), and DNP rows have no actual so they are never in.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from .models import BASELINE

BOOT_B = 2000
BOOT_SEED = 20261219
LEVEL = 0.95
METRICS = {"brier": ("g", "brier"), "pts_mae": ("p", "pts"), "reb_mae": ("p", "reb"), "ast_mae": ("p", "ast")}


def _per_game(g: pd.DataFrame, p: pd.DataFrame, models: list[str]) -> dict[str, pd.DataFrame]:
    """metric -> frame indexed by game_id with, per model, the loss sum and the count, plus the game's date."""
    out: dict[str, pd.DataFrame] = {}
    for name, (kind, stat) in METRICS.items():
        if kind == "g":
            d = g.assign(_v=g["brier"])
        else:
            d = p[p["stat"] == stat].assign(_v=p["ae"])
        if d.empty:
            continue
        s = d.pivot_table(index="game_id", columns="model", values="_v", aggfunc="sum").reindex(columns=models).fillna(0.0)
        c = d.pivot_table(index="game_id", columns="model", values="_v", aggfunc="count").reindex(columns=models).fillna(0.0)
        dt = d.groupby("game_id")["date"].first()
        out[name] = pd.concat({"sum": s, "cnt": c}, axis=1).assign(date=dt)
    return out


def build(g: pd.DataFrame, p: pd.DataFrame, models: list[str], rolling_days: int,
          b: int = BOOT_B, seed: int = BOOT_SEED) -> dict[str, Any]:
    dates = sorted(set(g["date"]) | set(p["date"]))
    if not dates or len(models) < 1:
        return {}
    per = _per_game(g, p, models)
    rng = np.random.default_rng(seed)
    lo_q, hi_q = 100 * (1 - LEVEL) / 2, 100 * (1 + LEVEL) / 2
    out: dict[str, Any] = {"bootstrap": {"resamples": b, "seed": seed, "level": LEVEL, "unit": "whole games",
                                         "window_dates": rolling_days}, "dates": dates, "n_games": {}, "metrics": {}}
    for name, df in per.items():
        S = df["sum"].to_numpy(dtype=float)       # games x models
        C = df["cnt"].to_numpy(dtype=float)
        gdate = df["date"].to_numpy()
        res: dict[str, Any] = {m: {"value": [], "lo": [], "hi": []} for m in models}
        gap: dict[str, Any] = {m: {"diff": [], "lo": [], "hi": [], "within_noise": []} for m in models if m != BASELINE}
        ng = []
        bi = models.index(BASELINE) if BASELINE in models else None
        for i in range(len(dates)):
            win = set(dates[max(0, i - rolling_days + 1): i + 1])
            sel = np.isin(gdate, list(win))
            k = int(sel.sum())
            ng.append(k)
            if k < 2:
                for m in models:
                    for key in ("value", "lo", "hi"):
                        res[m][key].append(None)
                for m in gap:
                    for key in ("diff", "lo", "hi", "within_noise"):
                        gap[m][key].append(None)
                continue
            s, c = S[sel], C[sel]
            idx = rng.integers(0, k, (b, k))
            bs, bc = s[idx].sum(axis=1), c[idx].sum(axis=1)       # b x models
            with np.errstate(divide="ignore", invalid="ignore"):
                dist = bs / bc
                point = s.sum(axis=0) / c.sum(axis=0)
            for j, m in enumerate(models):
                col = dist[:, j]
                col = col[np.isfinite(col)]
                lo, hi = (np.percentile(col, [lo_q, hi_q]) if len(col) else (np.nan, np.nan))
                res[m]["value"].append(round(float(point[j]), 4))
                res[m]["lo"].append(round(float(lo), 4))
                res[m]["hi"].append(round(float(hi), 4))
            if bi is not None:
                for j, m in enumerate(models):
                    if m == BASELINE:
                        continue
                    d = dist[:, j] - dist[:, bi]   # model minus baseline, negative = model better
                    d = d[np.isfinite(d)]
                    lo, hi = np.percentile(d, [lo_q, hi_q])
                    gap[m]["diff"].append(round(float(point[j] - point[bi]), 4))
                    gap[m]["lo"].append(round(float(lo), 4))
                    gap[m]["hi"].append(round(float(hi), 4))
                    gap[m]["within_noise"].append(bool(lo <= 0 <= hi))
        out["n_games"][name] = ng
        out["metrics"][name] = {"models": res, "vs_baseline": gap}
    return out
