"""Display-time grading. The ledger never stores a result or a tolerance.

Rules (config/tolerances.json):
  interval  win if low <= actual <= high, using the interval stored with the prediction
  percent   win if |actual - pred| <= max(floor, pct * pred)
  game      win if the picked side wins (pick = home when P(home) >= 0.5)
A row with no actual is a void: nothing to grade.

`grade_scalar` is the reference. `grade_frame` is the vectorised version used for aggregates and is
tested to agree with it. The browser has a mirror in src/lib/grading.ts that reads the same JSON.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
TOLERANCES_FILE = ROOT / "config" / "tolerances.json"
MODES = ("interval", "percent")


def load_tolerances(path: Path = TOLERANCES_FILE) -> dict[str, Any]:
    cfg = json.loads(Path(path).read_text())
    for stat, t in cfg["stats"].items():
        for key in ("headline", "secondary"):
            if t[key] not in MODES:
                raise ValueError(f"{stat}.{key} must be one of {MODES}")
        if "percent" not in t or "pct" not in t["percent"] or "floor" not in t["percent"]:
            raise ValueError(f"{stat} needs percent.pct and percent.floor")
    return cfg


def percent_tolerance(cfg: dict[str, Any], stat: str, pred: float) -> float:
    t = cfg["stats"][stat]["percent"]
    return max(float(t["floor"]), float(t["pct"]) * pred)


def grade_scalar(cfg: dict[str, Any], kind: str, stat: str, pred: float, low: float | None, high: float | None,
                 actual: float | None, mode: str | None = None) -> str:
    """'win' | 'loss' | 'void'. mode is 'headline', 'secondary', 'interval' or 'percent' (players only)."""
    if actual is None or (isinstance(actual, float) and np.isnan(actual)):
        return "void"
    if kind == "game":
        return "win" if (pred >= 0.5) == (actual >= 0.5) else "loss"
    mode = resolve_mode(cfg, stat, mode)
    if mode == "interval":
        if low is None or high is None:
            return "void"
        return "win" if low <= actual <= high else "loss"
    return "win" if abs(actual - pred) <= percent_tolerance(cfg, stat, pred) else "loss"


def resolve_mode(cfg: dict[str, Any], stat: str, mode: str | None) -> str:
    if mode in (None, "headline"):
        return cfg["stats"][stat]["headline"]
    if mode == "secondary":
        return cfg["stats"][stat]["secondary"]
    if mode in MODES:
        return mode
    raise ValueError(mode)


def grade_frame(cfg: dict[str, Any], df: pd.DataFrame, mode: str | None = None) -> pd.Series:
    """Vectorised grading of ledger rows (columns kind, stat, pred, low, high, actual)."""
    out = pd.Series("void", index=df.index, dtype=object)
    graded = df["actual"].notna()
    game = graded & (df["kind"] == "game")
    out[game] = np.where((df.loc[game, "pred"] >= 0.5) == (df.loc[game, "actual"] >= 0.5), "win", "loss")
    for stat in cfg["stats"]:
        sel = graded & (df["kind"] == "player") & (df["stat"] == stat)
        if not sel.any():
            continue
        m = resolve_mode(cfg, stat, mode)
        d = df[sel]
        if m == "interval":
            ok = d["low"].notna() & d["high"].notna()
            win = (d["low"] <= d["actual"]) & (d["actual"] <= d["high"])
            res = np.where(ok, np.where(win, "win", "loss"), "void")
        else:
            t = cfg["stats"][stat]["percent"]
            tol = np.maximum(float(t["floor"]), float(t["pct"]) * d["pred"])
            res = np.where((d["actual"] - d["pred"]).abs() <= tol, "win", "loss")
        out[sel] = res
    return out
