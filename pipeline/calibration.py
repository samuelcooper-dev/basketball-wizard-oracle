"""Walk-forward calibration of game win probabilities (Platt scaling).

A calibrator is fitted on raw out-of-sample probabilities for games strictly before the prediction date,
together with how those games ended, and then applied to the raw probability. It never sees the games it
scores: for a prediction on date D the fit uses dates < D only.

Raw probabilities for the burn-in period (before the scored window) come from the same walk-forward models,
so each one was itself made without seeing its own game. They are cached in pipeline/cache/calib_hist.csv.gz
(model, date, game_id, p_raw, y). Live predictions are calibrated with the history plus the raw
probabilities of live games that have finished.

Platt scaling (logistic regression on logit(p), two parameters) was chosen before looking at the scored window,
because a few hundred games are too few for a stepwise isotonic fit. Isotonic is computed for comparison only and
never shipped.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
from sklearn.isotonic import IsotonicRegression
from sklearn.linear_model import LogisticRegression

ROOT = Path(__file__).resolve().parent.parent
HIST_FILE = ROOT / "pipeline" / "cache" / "calib_hist.csv.gz"
HIST_COLS = ["model", "date", "game_id", "p_raw", "y"]
MIN_FIT = 100
SUFFIX = "+platt"
CLIP = 1e-4
BINS = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]


def _logit(p: np.ndarray) -> np.ndarray:
    p = np.clip(np.asarray(p, dtype=float), CLIP, 1 - CLIP)
    return np.log(p / (1 - p))


class Platt:
    def __init__(self, a: float = 1.0, b: float = 0.0, n: int = 0):
        self.a, self.b, self.n = a, b, n

    @classmethod
    def fit(cls, p: np.ndarray, y: np.ndarray) -> "Platt":
        y = np.asarray(y, dtype=int)
        if len(y) < MIN_FIT or len(set(y.tolist())) < 2:
            return cls()
        lr = LogisticRegression(C=1e6, solver="lbfgs", max_iter=500).fit(_logit(p).reshape(-1, 1), y)
        return cls(float(lr.coef_[0, 0]), float(lr.intercept_[0]), int(len(y)))

    @property
    def active(self) -> bool:
        return self.n >= MIN_FIT

    def apply(self, p: np.ndarray) -> np.ndarray:
        if not self.active:
            return np.asarray(p, dtype=float)
        return 1.0 / (1.0 + np.exp(-(self.a * _logit(p) + self.b)))


def _isotonic_apply(p_tr: np.ndarray, y_tr: np.ndarray, p: np.ndarray) -> np.ndarray:
    iso = IsotonicRegression(y_min=0.01, y_max=0.99, out_of_bounds="clip").fit(p_tr, y_tr)
    return iso.predict(p)


def walk_forward(hist: pd.DataFrame, target: pd.DataFrame, method: str = "platt") -> tuple[np.ndarray, np.ndarray]:
    """Calibrated probabilities for `target` rows (columns date, p_raw, y) and the training size used for each.

    hist and target are for one model. For a target row dated D the fit uses hist rows and earlier target rows
    with date < D. Rows with fewer than MIN_FIT training games are returned unchanged (n_fit shows it)."""
    allr = pd.concat([hist[["date", "p_raw", "y"]], target[["date", "p_raw", "y"]]], ignore_index=True)
    out = target["p_raw"].to_numpy(dtype=float).copy()
    n_fit = np.zeros(len(target), dtype=int)
    tdates = target["date"].to_numpy()
    for d in sorted(set(tdates.tolist())):
        tr = allr[allr["date"] < d]
        tr = tr[tr["y"].notna()]
        if len(tr) < MIN_FIT:
            continue
        m = tdates == d
        praw = target["p_raw"].to_numpy(dtype=float)[m]
        if method == "platt":
            out[m] = Platt.fit(tr["p_raw"].to_numpy(), tr["y"].to_numpy()).apply(praw)
        else:
            out[m] = _isotonic_apply(tr["p_raw"].to_numpy(), tr["y"].to_numpy(), praw)
        n_fit[m] = len(tr)
    return out, n_fit


# ------------------------------------------------------------------ history files

def load_hist(path: Path = HIST_FILE) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame(columns=HIST_COLS)
    return pd.read_csv(path, dtype={"game_id": str})


def save_hist(df: pd.DataFrame, path: Path = HIST_FILE) -> None:
    df = df[HIST_COLS].drop_duplicates(["model", "game_id"], keep="first").sort_values(["date", "game_id", "model"])
    df.assign(p_raw=df["p_raw"].round(5)).to_csv(path, index=False)


def raw_prob(game_entry: dict[str, Any]) -> float:
    """The raw model probability of a stored prediction. Records stored before calibration existed hold the raw value in home_win_prob."""
    return float(game_entry.get("home_win_prob_raw", game_entry["home_win_prob"]))


def live_history(records_by_date: dict[str, list[dict[str, Any]]], final: pd.DataFrame) -> pd.DataFrame:
    """History rows from stored live predictions whose games are final. final is indexed by game_id with home_score and away_score."""
    rows = []
    for recs in records_by_date.values():
        for rec in recs:
            gid = rec["game_id"]
            if gid not in final.index:
                continue
            t = final.loc[gid]
            y = float(t["home_score"] > t["away_score"])
            for n, g in rec["game"].items():
                rows.append((n, rec["date"], str(gid), raw_prob(g), y))
    return pd.DataFrame(rows, columns=HIST_COLS)


def live_calibrators(hist: pd.DataFrame, live: pd.DataFrame, models: list[str], before: str) -> dict[str, Platt]:
    """One Platt calibrator per model, fitted on every history row dated before `before`."""
    allr = pd.concat([hist, live], ignore_index=True).drop_duplicates(["model", "game_id"], keep="first")
    allr = allr[(allr["date"] < before) & allr["y"].notna()]
    return {n: Platt.fit(allr.loc[allr["model"] == n, "p_raw"].to_numpy(), allr.loc[allr["model"] == n, "y"].to_numpy()) for n in models}


# ------------------------------------------------------------------ reporting

def reliability(p: np.ndarray, y: np.ndarray) -> list[dict[str, Any]]:
    """Picked-side reliability: confidence = max(p, 1-p); hit = the picked side won."""
    p, y = np.asarray(p, dtype=float), np.asarray(y, dtype=float)
    conf = np.maximum(p, 1 - p)
    hit = ((p >= 0.5) == (y >= 0.5)).astype(float)
    out = []
    for lo, hi in zip(BINS[:-1], BINS[1:]):
        m = (conf >= lo) & (conf < hi)
        out.append({"lo": lo, "hi": min(hi, 1.0), "n": int(m.sum()),
                    "mean_conf": round(float(conf[m].mean()), 4) if m.any() else None,
                    "hit_rate": round(float(hit[m].mean()), 4) if m.any() else None})
    m = (conf >= 0.7) & (conf < 0.9)
    out.append({"lo": 0.7, "hi": 0.9, "n": int(m.sum()), "pooled": True,
                "mean_conf": round(float(conf[m].mean()), 4) if m.any() else None,
                "hit_rate": round(float(hit[m].mean()), 4) if m.any() else None})
    return out


def scores(p: np.ndarray, y: np.ndarray) -> dict[str, float]:
    pc = np.clip(np.asarray(p, dtype=float), CLIP, 1 - CLIP)
    y = np.asarray(y, dtype=float)
    return {"brier": round(float(np.mean((pc - y) ** 2)), 4),
            "log_loss": round(float(-np.mean(y * np.log(pc) + (1 - y) * np.log(1 - pc))), 4)}
