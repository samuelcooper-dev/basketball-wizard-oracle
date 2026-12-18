"""Walk-forward backtest for all three contenders, and the learning curve.

Walk-forward: for each refit date D, every model is trained on rows dated strictly before D, then
predicts games dated D up to the next refit date. All three models share the same refit dates, the same
training rows and the same feature rows. No model scores a game with weights trained on or after its date.
Features are leak-free by construction (see design.py) and by test (tests/test_models.py).

Learning curve: train on the most recent 1, 2, 3 ... "months" (30 game dates each) before a fixed test
window, score all models on that same fixed test set.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import ledger
from . import models as M
from .features import STATS
from .predict import Frames, fit_all, training_sets

log = logging.getLogger("pipeline.backtest")
ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config" / "versus.json").read_text())
GAME_DATES_PER_MONTH = 30


def _days(a: str, b: str) -> int:
    return (date.fromisoformat(a) - date.fromisoformat(b)).days


def refit_blocks(dates: list[str], refit_days: int) -> list[tuple[str, list[str]]]:
    """[(fit_date, [game dates scored with that fit])]. The fit uses data strictly before fit_date."""
    blocks: list[tuple[str, list[str]]] = []
    for d in dates:
        if not blocks or _days(d, blocks[-1][0]) >= refit_days:
            blocks.append((d, [d]))
        else:
            blocks[-1][1].append(d)
    return blocks


def walk_forward(f: Frames, start: str, refit_days: int, names: list[str] | None = None,
                 end: str | None = None, injury: bool = True) -> dict[str, dict[str, Any]]:
    """{model: {"games": DataFrame, "players": {stat: DataFrame}, "rows_p": DataFrame}} over dates >= start."""
    names = names or M.MODEL_IDS
    dates = sorted(d for d in f.gd.loc[f.gd["home_win"].notna(), "date"].unique() if d >= start and (end is None or d <= end))
    g_out: dict[str, list[pd.DataFrame]] = {n: [] for n in names}
    p_out: dict[str, dict[str, list[pd.DataFrame]]] = {n: {s: [] for s in STATS} for n in names}
    p_rows: list[pd.DataFrame] = []
    fit_times = {n: 0.0 for n in names}
    for fit_date, block in refit_blocks(dates, refit_days):
        g_tr, p_tr = training_sets(f, fit_date)
        gq = f.gd[f.gd["date"].isin(block)]
        pq = f.el[f.el["date"].isin(block)]
        p_rows.append(pq)
        for n in names:
            t = time.perf_counter()
            m = M.make(n, injury=injury).fit(g_tr, p_tr)
            fit_times[n] += time.perf_counter() - t
            g_out[n].append(m.predict_games(gq).assign(game_id=gq["game_id"].to_numpy()))
            pred = m.predict_players(pq)
            for s in STATS:
                p_out[n][s].append(pred[s])
    rows_p = pd.concat(p_rows)
    out = {}
    for n in names:
        out[n] = {"games": pd.concat(g_out[n]), "players": {s: pd.concat(v) for s, v in p_out[n].items()},
                  "fit_seconds": round(fit_times[n], 1)}
    out["_rows_p"] = rows_p  # type: ignore[assignment]
    return out


def ledger_rows(f: Frames, wf: dict[str, Any], origin: str = "backfilled") -> list[list[Any]]:
    rows: list[list[Any]] = []
    rows_p: pd.DataFrame = wf["_rows_p"]
    gd = f.gd.set_index("game_id")
    for n in M.MODEL_IDS:
        if n not in wf:
            continue
        gv, pv = M.VERSIONS[n]
        gp = wf[n]["games"]
        for gid, prob, margin in zip(gp["game_id"], gp["home_prob"], gp["margin"]):
            r = gd.loc[gid]
            rows.append(ledger.game_row(r["date"], gid, int(r["home_id"]), int(r["away_id"]), n, gv, float(prob), float(margin),
                                        int(r["home_score"]), int(r["away_score"]), origin, None))
        pr = wf[n]["players"]
        for s in STATS:
            d = pr[s]
            for gid, dt, tid, oid, pid, mins, actual, pred, lo, hi, inj_st, share in zip(
                    rows_p["game_id"], rows_p["date"], rows_p["team_id"], rows_p["opp_id"], rows_p["player_id"],
                    rows_p["min"], rows_p[s], d["pred"], d["low"], d["high"], rows_p["inj_status"], rows_p["out_share"]):
                act = float(actual) if not np.isnan(mins) and mins > 0 else None
                rows.append(ledger.player_row(dt, gid, int(tid), int(oid), int(pid), s, n, pv, float(pred), float(lo), float(hi),
                                              act, origin, None, status=ledger.player_status(None if np.isnan(mins) else float(mins), act),
                                              lock_at=None, inj_status=inj_st if isinstance(inj_st, str) else None,
                                              inj_out_share=float(share)))
    return rows


# ------------------------------------------------------------------ learning curve

def score(names: list[str], fitted: dict[str, Any], gte: pd.DataFrame, pte: pd.DataFrame) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for n in names:
        m = fitted[n]
        gp = m.predict_games(gte)
        p = np.clip(gp["home_prob"].to_numpy(), 1e-4, 1 - 1e-4)
        y = gte["home_win"].to_numpy()
        pp = m.predict_players(pte)
        out[n] = {
            "brier": round(float(np.mean((p - y) ** 2)), 4),
            "log_loss": round(float(-np.mean(y * np.log(p) + (1 - y) * np.log(1 - p))), 4),
            "margin_mae": round(float(np.mean(np.abs(gp["margin"].to_numpy() - gte["margin"].to_numpy()))), 3),
            "mae": {s: round(float(np.mean(np.abs(pp[s]["pred"].to_numpy() - pte[s].to_numpy()))), 3) for s in STATS},
            "coverage": {s: round(float(np.mean((pte[s].to_numpy() >= pp[s]["low"].to_numpy()) & (pte[s].to_numpy() <= pp[s]["high"].to_numpy()))), 3)
                         for s in STATS},
        }
    return out


def learning_curve(f: Frames, test_from: str, test_to: str, sizes: list[int]) -> dict[str, Any]:
    gte = f.gd[(f.gd["date"] >= test_from) & (f.gd["date"] <= test_to) & f.gd["home_win"].notna()]
    pte = f.el[(f.el["date"] >= test_from) & (f.el["date"] <= test_to) & f.el["min"].notna()]
    past = sorted(f.gd.loc[(f.gd["date"] < test_from) & f.gd["home_win"].notna(), "date"].unique())
    points, seen = [], set()
    for k in sizes + [None]:
        n_dates = len(past) if k is None else min(k * GAME_DATES_PER_MONTH, len(past))
        if n_dates in seen:
            continue
        seen.add(n_dates)
        since = past[-n_dates]
        g_tr, p_tr = training_sets(f, test_from, since)
        t = time.perf_counter()
        fitted = {n: M.make(n).fit(g_tr, p_tr) for n in M.MODEL_IDS}
        points.append({
            "months": round(n_dates / GAME_DATES_PER_MONTH, 2), "game_dates": n_dates, "train_from": since,
            "train_to": past[-1], "n_train_games": int(len(g_tr)), "n_train_player_rows": int(len(p_tr)),
            "fit_seconds": round(time.perf_counter() - t, 1), "models": score(M.MODEL_IDS, fitted, gte, pte),
        })
        log.info("learning curve %.1f months: %s", points[-1]["months"],
                 {n: points[-1]["models"][n]["brier"] for n in M.MODEL_IDS})
    return {
        "unit": f"1 month = {GAME_DATES_PER_MONTH} game dates immediately before the test window",
        "test": {"from": test_from, "to": test_to, "n_games": int(len(gte)), "n_player_rows": int(len(pte))},
        "note": "Baseline is not trained, so its error is the same at every size.",
        "points": points,
    }


def leak_free_check(f: Frames, probe_date: str) -> None:
    """Sanity guard used by tests: no training row may be dated on or after the fit date."""
    g, p = training_sets(f, probe_date)
    assert (g["date"] < probe_date).all() and (p["date"] < probe_date).all()
