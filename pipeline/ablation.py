"""Ablation: the same walk-forward backtest with and without the injury features, for every contender.

Both arms use the same frames, the same refit schedule and the same training cutoff. The only change is the
`injury` flag on the models. Differences are reported as (with injury features) minus (without), so a negative
number on an error metric means the injury features helped. Each difference carries a paired standard error and is
labelled "within noise" unless it is larger than two of them.
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np
import pandas as pd

from . import backtest
from . import models as M
from .features import STATS
from .predict import Frames

PLAYER_STATS = list(STATS)


BOOT_B = 4000
BOOT_SEED = 20261218


def _game_losses(f: Frames, wf: dict[str, Any], n: str) -> pd.DataFrame:
    gp = wf[n]["games"].reset_index(drop=True)
    gd = f.gd.set_index("game_id").loc[gp["game_id"]]
    p = np.clip(gp["home_prob"].to_numpy(), 1e-4, 1 - 1e-4)
    y = gd["home_win"].to_numpy(dtype=float)
    return pd.DataFrame({
        "game_id": gp["game_id"].to_numpy(),
        "brier": (p - y) ** 2,
        "log_loss": -(y * np.log(p) + (1 - y) * np.log(1 - p)),
        "margin_ae": np.abs(gp["margin"].to_numpy() - gd["margin"].to_numpy()),
    })


def _player_losses(wf: dict[str, Any], n: str) -> pd.DataFrame:
    rows_p: pd.DataFrame = wf["_rows_p"].reset_index(drop=True)
    mins = rows_p["min"].to_numpy(dtype=float)
    played = ~np.isnan(mins) & (mins > 0)  # DNP rows have no actual and are not scored
    out = {s: np.abs(wf[n]["players"][s]["pred"].to_numpy() - rows_p[s].to_numpy(dtype=float))[played] for s in PLAYER_STATS}
    out["game_id"] = rows_p["game_id"].to_numpy()[played]
    return pd.DataFrame(out)


def cluster_bootstrap(d: np.ndarray, clusters: np.ndarray, b: int = BOOT_B, seed: int = BOOT_SEED) -> np.ndarray:
    """Bootstrap distribution of mean(d), resampling whole games (clusters) with replacement.

    Lines from one game share the same opponent, pace and game flow, so they are correlated. Resampling single
    lines would understate the spread. Each resample draws as many games as there are in the data."""
    codes, uniq = pd.factorize(clusters)
    k = len(uniq)
    sum_d = np.bincount(codes, weights=d, minlength=k)
    cnt = np.bincount(codes, minlength=k).astype(float)
    rng = np.random.default_rng(seed)
    out = np.empty(b)
    for i in range(b):
        idx = rng.integers(0, k, k)
        out[i] = sum_d[idx].sum() / cnt[idx].sum()
    return out


def _diff(off: np.ndarray, on: np.ndarray, clusters: np.ndarray) -> dict[str, Any]:
    """with minus without, per row. The interval is a game-clustered percentile bootstrap, 95%.
    The verdict is 'within noise' unless that interval excludes 0. The old independent-rows SE is kept for comparison."""
    d = on - off
    n = int(len(d))
    mean = float(d.mean())
    naive = float(d.std(ddof=1) / np.sqrt(n))
    boot = cluster_bootstrap(d, clusters)
    lo, hi = (float(x) for x in np.percentile(boot, [2.5, 97.5]))
    verdict = "within noise" if lo <= 0 <= hi else ("helped" if mean < 0 else "hurt")
    return {"n": n, "n_games": int(len(np.unique(clusters))), "without": round(float(off.mean()), 4), "with": round(float(on.mean()), 4),
            "diff": round(mean, 5), "ci95": [round(lo, 5), round(hi, 5)], "boot_se": round(float(boot.std(ddof=1)), 5),
            "naive_se": round(naive, 5), "verdict": verdict}


def run(f: Frames, since: str, refit_days: int) -> dict[str, Any]:
    t0 = time.perf_counter()
    arms = {}
    for flag in (False, True):
        t = time.perf_counter()
        wf = backtest.walk_forward(f, since, refit_days, injury=flag)
        arms[flag] = (wf, round(time.perf_counter() - t, 1))
    off, on = arms[False][0], arms[True][0]
    models: dict[str, Any] = {}
    for n in M.MODEL_IDS:
        go, gn = _game_losses(f, off, n), _game_losses(f, on, n)
        po, pn = _player_losses(off, n), _player_losses(on, n)
        models[n] = {
            "games": {k: _diff(go[k].to_numpy(), gn[k].to_numpy(), go["game_id"].to_numpy()) for k in go.columns if k != "game_id"},
            "players": {s: _diff(po[s].to_numpy(), pn[s].to_numpy(), po["game_id"].to_numpy()) for s in PLAYER_STATS},
        }
    return {"note": "Same walk-forward backtest with and without injury features. diff = with minus without on an error "
                    "metric, so negative means the injury features helped. ci95 is a game-clustered bootstrap (whole games resampled "
                    f"with replacement, {BOOT_B} resamples, seed {BOOT_SEED}) and the verdict is 'within noise' unless that interval excludes 0. "
                    "naive_se is the old independent-rows standard error, kept for comparison. Game probabilities here are the raw model output, before calibration. "
                    "Injury status uses the two-level scale (out, day-to-day) that ESPN provides live.",
            "window_from": since, "refit_days": refit_days,
            "games_scored": int(len(_game_losses(f, on, M.MODEL_IDS[0]))),
            "player_lines_scored": int(len(_player_losses(on, M.MODEL_IDS[0]))),
            "seconds": {"without_injury": arms[False][1], "with_injury": arms[True][1], "total": round(time.perf_counter() - t0, 1)},
            "models": models}
