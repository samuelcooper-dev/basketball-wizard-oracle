"""The ledger: every prediction ever made, graded against the final box score. Append only.

Two files, never mixed:
  public/data/ledger.json              origin == "live"        predictions made before tipoff by the nightly run
  public/data/ledger.backfilled.json   origin == "backfilled"  walk-forward backtest rows

Compact column format keeps the file small: {"columns": [...], "rows": [[...], ...]}.
Rows are never edited. A row id already present is never rewritten.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "public" / "data"
LIVE_FILE = DATA / "ledger.json"
BACKFILL_FILE = DATA / "ledger.backfilled.json"
TOLERANCES = json.loads((ROOT / "config" / "tolerances.json").read_text())

COLUMNS = [
    "id", "date", "game_id", "kind", "stat", "team_id", "team", "subject_id", "subject",
    "pred", "low", "high", "conf", "base_season", "base_l10",
    "actual", "tol", "result", "margin_pred", "margin_actual", "model", "origin", "made_at",
]
IDX = {c: i for i, c in enumerate(COLUMNS)}


def tolerance(stat: str, pred: float) -> float:
    t = TOLERANCES[stat]
    return max(float(t["floor"]), float(t["pct"]) * pred)


def player_row(date: str, game_id: str, team_id: int, team: str, player_id: int, name: str, stat: str,
               rec: dict[str, float], actual: float | None, model: str, origin: str, made_at: str | None) -> list[Any]:
    pred = rec["pred"]
    tol = tolerance(stat, pred)
    if actual is None:
        result = "void"  # did not play: nothing to grade
    else:
        result = "win" if abs(actual - pred) <= tol else "loss"
    return [f"{game_id}:player:{stat}:{player_id}", date, game_id, "player", stat, team_id, team, player_id, name,
            round(pred, 2), round(rec["low"], 2), round(rec["high"], 2), None,
            round(rec["base_season"], 2), round(rec["base_l10"], 2),
            actual, round(tol, 2), result, None, None, model, origin, made_at]


def game_row(date: str, game_id: str, home: dict, away: dict, home_prob: float, pred_margin: float,
             home_score: int | None, away_score: int | None, model: str, origin: str, made_at: str | None) -> list[Any]:
    pick = home if home_prob >= 0.5 else away
    conf = max(home_prob, 1 - home_prob)
    if home_score is None or away_score is None:
        actual, result, m_actual = None, "void", None
    else:
        home_won = home_score > away_score
        actual = 1 if home_won else 0
        result = "win" if (home_prob >= 0.5) == home_won else "loss"
        m_actual = home_score - away_score
    return [f"{game_id}:game:win", date, game_id, "game", "win", pick["id"], pick["abbr"], pick["id"], pick["abbr"],
            round(home_prob, 4), None, None, round(conf, 4), None, None,
            actual, None, result, round(pred_margin, 2), m_actual, model, origin, made_at]


def load(path: Path) -> list[list[Any]]:
    if not path.exists():
        return []
    blob = json.loads(path.read_text())
    if blob.get("columns") != COLUMNS:
        raise ValueError(f"{path} has a different column layout than ledger.py")
    return blob["rows"]


def save(path: Path, rows: list[list[Any]], extra: dict[str, Any] | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = {"schema": 1, "columns": COLUMNS, **(extra or {}), "rows": rows}
    path.write_text(json.dumps(blob, separators=(",", ":")))


def append_only(path: Path, new_rows: list[list[Any]], extra: dict[str, Any] | None = None) -> int:
    """Add rows whose id is not already present. Returns how many were added. Existing rows are untouched."""
    rows = load(path)
    seen = {r[IDX["id"]] for r in rows}
    fresh = [r for r in new_rows if r[IDX["id"]] not in seen]
    if fresh:
        rows.extend(fresh)
        rows.sort(key=lambda r: (r[IDX["date"]], r[IDX["game_id"]], r[IDX["id"]]))
        save(path, rows, extra)
    return len(fresh)


# ---------------------------------------------------------------- aggregates

def _record(rows: list[list[Any]]) -> dict[str, Any]:
    w = sum(1 for r in rows if r[IDX["result"]] == "win")
    l = sum(1 for r in rows if r[IDX["result"]] == "loss")
    v = sum(1 for r in rows if r[IDX["result"]] == "void")
    return {"wins": w, "losses": l, "voids": v, "rate": round(w / (w + l), 4) if (w + l) else None}


def accuracy_section(rows: list[list[Any]]) -> dict[str, Any]:
    """Aggregates computed only from ledger rows. Nothing here is typed by hand."""
    g = lambda r, c: r[IDX[c]]  # noqa: E731
    games = [r for r in rows if g(r, "kind") == "game" and g(r, "result") != "void"]
    out: dict[str, Any] = {"rows": len(rows), "from": min((g(r, "date") for r in rows), default=None),
                           "to": max((g(r, "date") for r in rows), default=None)}

    # ---- games
    gsec: dict[str, Any] = {"record": _record([r for r in rows if g(r, "kind") == "game"])}
    if games:
        probs = [g(r, "pred") for r in games]
        home_won = [g(r, "actual") for r in games]
        brier = sum((p - y) ** 2 for p, y in zip(probs, home_won)) / len(games)
        always_home = sum(home_won) / len(games)
        m_err = [abs(g(r, "margin_pred") - g(r, "margin_actual")) for r in games]
        mean_margin = sum(g(r, "margin_actual") for r in games) / len(games)
        m_base = [abs(mean_margin - g(r, "margin_actual")) for r in games]
        gsec.update({
            "brier": round(brier, 4),
            "brier_coin_flip": 0.25,
            "home_always_rate": round(always_home, 4),
            "margin_mae": round(sum(m_err) / len(m_err), 3),
            "margin_mae_baseline_mean": round(sum(m_base) / len(m_base), 3),
        })
        bins = []
        for lo in [i / 10 for i in range(10)]:
            sel = [(p, y) for p, y in zip(probs, home_won) if lo <= p < lo + 0.1 or (lo == 0.9 and p == 1.0)]
            if sel:
                bins.append({"lo": lo, "hi": round(lo + 0.1, 1), "n": len(sel),
                             "mean_pred": round(sum(p for p, _ in sel) / len(sel), 4),
                             "home_win_rate": round(sum(y for _, y in sel) / len(sel), 4)})
        gsec["calibration"] = bins
        bands = []
        for lo, hi in [(0.5, 0.6), (0.6, 0.7), (0.7, 0.8), (0.8, 1.01)]:
            sel = [r for r in games if lo <= g(r, "conf") < hi]
            if sel:
                bands.append({"band": f"{int(lo*100)}-{min(int(hi*100), 100)}", **_record(sel)})
        gsec["by_confidence_band"] = bands
    teams: dict[str, list] = {}
    for r in rows:
        if g(r, "kind") == "game":
            teams.setdefault(g(r, "team"), []).append(r)
    gsec["by_team"] = {t: _record(v) for t, v in sorted(teams.items())}
    out["games"] = gsec

    # ---- players
    psec: dict[str, Any] = {}
    for stat in ("pts", "reb", "ast"):
        sel_all = [r for r in rows if g(r, "kind") == "player" and g(r, "stat") == stat]
        sel = [r for r in sel_all if g(r, "result") != "void"]
        s: dict[str, Any] = {"record": _record(sel_all)}
        if sel:
            n = len(sel)
            s["mae"] = round(sum(abs(g(r, "pred") - g(r, "actual")) for r in sel) / n, 3)
            s["mae_base_season"] = round(sum(abs(g(r, "base_season") - g(r, "actual")) for r in sel) / n, 3)
            s["mae_base_l10"] = round(sum(abs(g(r, "base_l10") - g(r, "actual")) for r in sel) / n, 3)
            inside = sum(1 for r in sel if g(r, "low") <= g(r, "actual") <= g(r, "high"))
            s["band_coverage"] = round(inside / n, 4)
        by_team: dict[str, list] = {}
        for r in sel_all:
            by_team.setdefault(g(r, "team"), []).append(r)
        s["by_team"] = {t: _record(v) for t, v in sorted(by_team.items())}
        psec[stat] = s
    out["players"] = psec
    out["models"] = sorted({g(r, "model") for r in rows})
    return out


def sanitize(obj: Any) -> Any:
    """JSON has no NaN. Replace non-finite floats with None so the UI never sees invalid JSON."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [sanitize(v) for v in obj]
    return obj
