"""Aggregates for the Oracle's Record and the Versus page. Everything here is computed from ledger rows.

No number is typed by hand. Win or loss comes from grading.py at call time, so changing
config/tolerances.json changes every record on the next run without touching a ledger row.

Two views:
  accuracy(...)  per model, on that model's own rows: records (headline and secondary), MAE, Brier, calibration.
  versus(...)    all models on the SAME set of games and player lines (the intersection), so no model is
                 flattered by having been scored on easier games. Includes daily sums, cumulative and rolling
                 series, a paired standard error for each gap, and the "who is ahead" summary.

Claims: a model is only called ahead when there are at least `min_graded_for_claim` graded predictions and the
gap to the runner up is larger than twice its paired standard error. Otherwise the label is
"within noise" or "too early".
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import bands, grading
from .models import BASELINE, MODEL_IDS

STATS = ("pts", "reb", "ast")
CLIP = 1e-4


# ---------------------------------------------------------------- frames

def graded_frames(rows: list[list[Any]]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """(games, players) frames that have an actual. Games carry sq error and log loss columns."""
    from .ledger import to_frame
    if not rows:
        empty = pd.DataFrame(columns=["date", "game_id", "model", "pred", "actual"])
        return empty, empty
    df = to_frame(rows)
    g = df[(df["kind"] == "game") & df["actual"].notna()].copy()
    p = df[(df["kind"] == "player") & df["actual"].notna()].copy()
    pc = g["pred"].clip(CLIP, 1 - CLIP)
    g["brier"] = (g["pred"] - g["actual"]) ** 2
    g["logloss"] = -(g["actual"] * np.log(pc) + (1 - g["actual"]) * np.log(1 - pc))
    g["margin_ae"] = (g["margin_pred"] - g["margin_actual"]).abs()
    g["pick_ok"] = ((g["pred"] >= 0.5) == (g["actual"] >= 0.5)).astype(int)
    p["ae"] = (p["pred"] - p["actual"]).abs()
    p["in_int"] = ((p["low"] <= p["actual"]) & (p["actual"] <= p["high"])).astype(float).where(p["low"].notna() & p["high"].notna())
    p["width"] = p["high"] - p["low"]
    return g, p


def dnp_keys(rows: list[list[Any]]) -> dict[str, set[str]]:
    """{model: {"game|player"}} for player lines voided because the player did not play (0 minutes or no box score).

    Counted on their own and never part of a record, MAE or interval coverage. A row from before schema 3 has no
    status, so a player row with no actual counts as a dnp."""
    from .ledger import to_frame
    if not rows:
        return {}
    df = to_frame(rows)
    d = df[(df["kind"] == "player") & ((df["status"] == "dnp") | (df["status"].isna() & df["actual"].isna()))]
    key = d["game_id"] + "|" + d["subject_id"].astype(str)
    return {str(m): set(k) for m, k in key.groupby(d["model"])}


def common_rows(g: pd.DataFrame, p: pd.DataFrame, models: list[str]) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Keep only games and player lines that every model in `models` predicted."""
    models = [m for m in models if m in set(g["model"]) | set(p["model"])]
    if len(models) < 2:
        return g, p
    gk = g.groupby("game_id")["model"].nunique()
    g = g[g["game_id"].isin(gk[gk >= len(models)].index) & g["model"].isin(models)]
    p = p.assign(_k=p["game_id"] + "|" + p["subject_id"].astype(str) + "|" + p["stat"])
    pk = p.groupby("_k")["model"].nunique()
    p = p[p["_k"].isin(pk[pk >= len(models)].index) & p["model"].isin(models)].drop(columns="_k")
    return g, p


# ---------------------------------------------------------------- records

def _record(res: pd.Series) -> dict[str, Any]:
    w, l, v = int((res == "win").sum()), int((res == "loss").sum()), int((res == "void").sum())
    return {"wins": w, "losses": l, "voids": v, "rate": round(w / (w + l), 4) if w + l else None}


def calibration_bins(pred: pd.Series, actual: pd.Series, n_bins: int = 10) -> list[dict[str, Any]]:
    edges = np.linspace(0, 1, n_bins + 1)
    idx = np.clip(np.digitize(pred.to_numpy(), edges) - 1, 0, n_bins - 1)
    out = []
    for b in range(n_bins):
        m = idx == b
        if m.any():
            out.append({"lo": round(float(edges[b]), 2), "hi": round(float(edges[b + 1]), 2), "n": int(m.sum()),
                        "mean_pred": round(float(pred.to_numpy()[m].mean()), 4),
                        "home_win_rate": round(float(actual.to_numpy()[m].mean()), 4)})
    return out


def confidence_bands(g: pd.DataFrame) -> list[dict[str, Any]]:
    """Accuracy of the picked side by how confident the model was in it. Shows over- and under-confidence."""
    if g.empty:
        return []
    conf = np.maximum(g["pred"], 1 - g["pred"])
    edges = [0.5, 0.6, 0.7, 0.8, 0.9, 1.0001]
    out = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf >= lo) & (conf < hi)
        if m.any():
            out.append({"lo": lo, "hi": min(hi, 1.0), "n": int(m.sum()), "mean_conf": round(float(conf[m].mean()), 4),
                        "pick_rate": round(float(g.loc[m, "pick_ok"].mean()), 4)})
    return out


def model_accuracy(g: pd.DataFrame, p: pd.DataFrame, cfg: dict[str, Any]) -> dict[str, Any]:
    """One model, its own rows."""
    out: dict[str, Any] = {"games": None, "players": {}}
    if len(g):
        res = grading.grade_frame(cfg, g)
        by_team = {str(tid): _record(res[d.index]) for tid, d in g.groupby("team_id")}  # keyed by home team id
        out["games"] = {
            "record": _record(res), "brier": round(float(g["brier"].mean()), 4), "log_loss": round(float(g["logloss"].mean()), 4),
            "margin_mae": round(float(g["margin_ae"].mean()), 3), "calibration": calibration_bins(g["pred"], g["actual"]),
            "confidence_bands": confidence_bands(g), "by_home_team": by_team,
        }
    for stat in STATS:
        d = p[p["stat"] == stat]
        if d.empty:
            continue
        head, sec = grading.grade_frame(cfg, d, "headline"), grading.grade_frame(cfg, d, "secondary")
        out["players"][stat] = {
            "headline_mode": cfg["stats"][stat]["headline"], "secondary_mode": cfg["stats"][stat]["secondary"],
            "headline": _record(head), "secondary": _record(sec),
            "mae": round(float(d["ae"].mean()), 3),
            "coverage": round(float(d["in_int"].mean()), 4) if d["in_int"].notna().any() else None,
            "mean_width": round(float(d["width"].mean()), 2) if d["width"].notna().any() else None,
            "by_team": {str(t): _record(head[x.index]) for t, x in d.groupby("team_id")},
        }
    return out


def accuracy(rows: list[list[Any]], cfg: dict[str, Any]) -> dict[str, Any]:
    g, p = graded_frames(rows)
    dnp = dnp_keys(rows)
    models = {}
    for m in MODEL_IDS:
        gm, pm = g[g["model"] == m], p[p["model"] == m]
        if gm.empty and pm.empty:
            continue
        models[m] = model_accuracy(gm, pm, cfg)
        models[m]["dnp_player_games"] = len(dnp.get(m, ()))
    dates = pd.concat([g["date"], p["date"]]) if len(g) or len(p) else pd.Series(dtype=str)
    return {"rows": len(rows), "from": dates.min() if len(dates) else None, "to": dates.max() if len(dates) else None,
            "models": models}


# ---------------------------------------------------------------- versus

def _paired(a: pd.Series, b: pd.Series) -> dict[str, Any]:
    """mean(a - b) with its paired standard error. a and b are per item losses (lower is better), same index."""
    d = (a - b).dropna()
    n = len(d)
    if n < 2:
        return {"n": n, "diff": None, "se": None}
    return {"n": n, "diff": round(float(d.mean()), 5), "se": round(float(d.std(ddof=1) / np.sqrt(n)), 5)}


def _label(n: int, gaps: dict[str, dict[str, Any]], leader: str | None, min_n: int) -> str:
    """'too early' under the minimum, 'leading' if the leader beats every rival by > 2 SE, else 'within noise'."""
    if n < min_n or leader is None:
        return "too early"
    for rival, gap in gaps.items():
        if rival == leader:
            continue
        if gap["diff"] is None or gap["se"] is None or abs(gap["diff"]) <= 2 * gap["se"]:
            return "within noise"
    return "leading"


def _leader_summary(loss: pd.DataFrame, n: int, min_n: int, nd: int) -> dict[str, Any]:
    """loss: rows = items, columns = models, values = per item loss. Lower is better."""
    means = loss.mean()
    leader = str(means.idxmin()) if len(means) else None
    gaps = {}
    for m in loss.columns:
        if leader and m != leader:
            gaps[m] = _paired(loss[m], loss[leader])  # positive diff = rival worse than leader
    base = means.get(BASELINE)
    out: dict[str, Any] = {"n": n, "values": {m: round(float(v), nd) for m, v in means.items()},
                           "leader": leader, "label": _label(n, gaps, leader, min_n), "gap_vs_leader": gaps}
    if base is not None and base > 0:
        out["skill_vs_baseline"] = {m: round(float(1 - v / base), 4) for m, v in means.items() if m != BASELINE}
    # per model paired gap against the baseline, so the page can say whether each beats the baseline
    if BASELINE in loss.columns:
        out["vs_baseline"] = {m: _paired(loss[BASELINE], loss[m]) for m in loss.columns if m != BASELINE}
    return out


def summary(g: pd.DataFrame, p: pd.DataFrame, models: list[str], min_n: int) -> dict[str, Any]:
    """Who is ahead, on common rows. Positive vs_baseline diff means the model has lower loss than the baseline."""
    out: dict[str, Any] = {"min_graded_for_claim": min_n, "models": models, "metrics": {}}
    if g["model"].nunique() >= 1 and len(g):
        gb = g.pivot(index="game_id", columns="model", values="brier")
        out["metrics"]["game_brier"] = _leader_summary(gb, len(gb), min_n, 4)
        gl = g.pivot(index="game_id", columns="model", values="logloss")
        out["metrics"]["game_log_loss"] = _leader_summary(gl, len(gl), min_n, 4)
        gm = g.pivot(index="game_id", columns="model", values="margin_ae")
        out["metrics"]["margin_mae"] = _leader_summary(gm, len(gm), min_n, 3)
        gp = g.pivot(index="game_id", columns="model", values="pick_ok")
        out["metrics"]["pick_rate"] = {"n": len(gp), "values": {m: round(float(v), 4) for m, v in gp.mean().items()},
                                       "note": "Share of games where the picked side won. Informational, not used to name a leader."}
    for stat in STATS:
        d = p[p["stat"] == stat]
        if d.empty:
            continue
        d = d.assign(_k=d["game_id"] + "|" + d["subject_id"].astype(str))
        ae = d.pivot(index="_k", columns="model", values="ae")
        out["metrics"][f"{stat}_mae"] = _leader_summary(ae, len(ae), min_n, 3)
        cov = d.groupby("model")["in_int"].mean()
        out["metrics"][f"{stat}_coverage"] = {"n": len(ae), "target": 0.8, "values": {m: round(float(v), 4) for m, v in cov.items() if pd.notna(v)}}
    leaders = {k: v["leader"] for k, v in out["metrics"].items() if "label" in v}
    labels = {k: v["label"] for k, v in out["metrics"].items() if "label" in v}
    tally: dict[str, int] = {}
    for k, lab in labels.items():
        if lab == "leading":
            tally[leaders[k]] = tally.get(leaders[k], 0) + 1
    out["leading_count"] = tally
    out["headline"] = ("too early" if all(l == "too early" for l in labels.values())
                       else (max(tally, key=lambda k: tally[k]) if tally else "within noise"))
    return out


def daily(g: pd.DataFrame, p: pd.DataFrame, models: list[str]) -> list[dict[str, Any]]:
    """Per date, per model sums. Everything the page needs for cumulative or rolling views is additive."""
    rows = []
    dates = sorted(set(g["date"]) | set(p["date"]))
    for d in dates:
        for m in models:
            gd, pd_ = g[(g["date"] == d) & (g["model"] == m)], p[(p["date"] == d) & (p["model"] == m)]
            if gd.empty and pd_.empty:
                continue
            rec: dict[str, Any] = {"date": d, "model": m, "games": int(len(gd)), "pick_ok": int(gd["pick_ok"].sum()) if len(gd) else 0,
                                   "brier_sum": round(float(gd["brier"].sum()), 5), "logloss_sum": round(float(gd["logloss"].sum()), 5),
                                   "margin_ae_sum": round(float(gd["margin_ae"].sum()), 3)}
            for s in STATS:
                x = pd_[pd_["stat"] == s]
                rec[s] = {"n": int(len(x)), "ae_sum": round(float(x["ae"].sum()), 2),
                          "in_int": int(x["in_int"].fillna(0).sum()), "n_int": int(x["in_int"].notna().sum())}
            rows.append(rec)
    return rows


def series(daily_rows: list[dict[str, Any]], models: list[str], rolling_days: int) -> dict[str, Any]:
    """Cumulative and rolling metrics per model, one point per date, plus Brier skill vs the baseline."""
    df = pd.DataFrame(daily_rows)
    out: dict[str, Any] = {"rolling_days": rolling_days, "models": {}}
    if df.empty:
        return out
    dates = sorted(df["date"].unique())
    for m in models:
        d = df[df["model"] == m].set_index("date").reindex(dates)
        d = d.fillna({"games": 0, "pick_ok": 0, "brier_sum": 0.0, "logloss_sum": 0.0, "margin_ae_sum": 0.0})
        cols: dict[str, np.ndarray] = {}
        for key in ("games", "pick_ok", "brier_sum", "logloss_sum", "margin_ae_sum"):
            cols[key] = d[key].to_numpy(dtype=float)
        for s in STATS:
            cols[f"{s}_n"] = np.array([x["n"] if isinstance(x, dict) else 0 for x in d[s]], dtype=float)
            cols[f"{s}_ae"] = np.array([x["ae_sum"] if isinstance(x, dict) else 0 for x in d[s]], dtype=float)

        def window(arr: np.ndarray, k: int | None) -> np.ndarray:
            c = np.cumsum(arr)
            if k is None:
                return c
            sh = np.concatenate([np.zeros(k), c[:-k]]) if len(c) > k else np.zeros_like(c)
            return c - sh[: len(c)]

        pts: dict[str, list[Any]] = {"date": dates}
        for tag, k in (("cum", None), ("roll", rolling_days)):
            n = window(cols["games"], k)
            with np.errstate(divide="ignore", invalid="ignore"):
                pts[f"{tag}_games"] = n.astype(int).tolist()
                pts[f"{tag}_brier"] = np.where(n > 0, window(cols["brier_sum"], k) / n, np.nan).round(4).tolist()
                pts[f"{tag}_pick_rate"] = np.where(n > 0, window(cols["pick_ok"], k) / n, np.nan).round(4).tolist()
                pts[f"{tag}_margin_mae"] = np.where(n > 0, window(cols["margin_ae_sum"], k) / n, np.nan).round(3).tolist()
                for s in STATS:
                    ns = window(cols[f"{s}_n"], k)
                    pts[f"{tag}_{s}_mae"] = np.where(ns > 0, window(cols[f"{s}_ae"], k) / ns, np.nan).round(3).tolist()
        out["models"][m] = pts
    base = out["models"].get(BASELINE)
    if base:
        for m, pts in out["models"].items():
            if m == BASELINE:
                continue
            for tag in ("cum", "roll"):
                b, x = np.array(base[f"{tag}_brier"], dtype=float), np.array(pts[f"{tag}_brier"], dtype=float)
                with np.errstate(divide="ignore", invalid="ignore"):
                    pts[f"{tag}_brier_skill"] = np.where(b > 0, 1 - x / b, np.nan).round(4).tolist()
    return out


def versus(rows: list[list[Any]], min_n: int, rolling_days: int) -> dict[str, Any]:
    g, p = graded_frames(rows)
    models = [m for m in MODEL_IDS if m in set(g["model"]) | set(p["model"])]
    g, p = common_rows(g, p, models)
    if g.empty and p.empty:
        return {"models": models, "n_games": 0, "n_player_lines": 0, "n_dnp_player_games": 0, "summary": None,
                "daily": [], "series": {}, "calibration": {}}
    dnp = dnp_keys(rows)
    common_dnp = set.intersection(*(dnp.get(m, set()) for m in models)) if models else set()
    cal = {m: {"bins": calibration_bins(g[g["model"] == m]["pred"], g[g["model"] == m]["actual"]),
               "confidence_bands": confidence_bands(g[g["model"] == m])} for m in models}
    d = daily(g, p, models)
    return {
        "models": models, "n_games": int(g["game_id"].nunique()), "n_player_lines": int(len(p) // max(len(models), 1)),
        "n_dnp_player_games": len(common_dnp),
        "from": min(g["date"].min() if len(g) else "9", p["date"].min() if len(p) else "9"),
        "to": max(g["date"].max() if len(g) else "", p["date"].max() if len(p) else ""),
        "note": "Every number is on the games and player lines that all models predicted, same rows, same cutoff.",
        "summary": summary(g, p, models, min_n), "calibration": cal,
        "daily": d, "series": series(d, models, rolling_days),
        "bands": bands.build(g, p, models, rolling_days),
    }
