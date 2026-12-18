"""The ledger (schema 2): every prediction ever made, one row per model per prediction. Append only.

A row stores the raw prediction, the interval and the actual. It never stores a result or a tolerance.
Win or loss is computed at display time by pipeline/grading.py from config/tolerances.json.

Layout, sharded by month so a page only fetches what it shows:
  public/data/ledger/live/YYYY-MM.json         origin "live"        made before tipoff by the nightly run
  public/data/ledger/backfilled/YYYY-MM.json   origin "backfilled"  walk-forward backtest, never mixed into live
  public/data/ledger/index.json                shard list with row counts and byte sizes

Row id (never stored, derived): game_id|kind|stat|subject_id|model. A row id already present is never rewritten.

Columns
  kind     "game" or "player"
  stat     "win" for games, "pts" | "reb" | "ast" for players
  subject  game: home team id (pred is P(home wins)).  player: player id
  pred     game: probability home wins.  player: predicted stat value
  low/high player: the model's own 80 percent interval (blank for games, and for baseline v1 rows a +-1 std band)
  actual   game: 1 if home won, else 0.  player: the stat line, or null if the player did not play
  margin_* game only: predicted and actual home margin
  status   player rows: "played" or "dnp". A player who recorded 0 minutes (or is not in the final box score)
           is "dnp": actual is null and the row is voided, never counted as a win, a loss or an error.
           A player who played limited minutes is "played". Null for game rows and for rows made before
           schema 3.
  lock_at  the real timestamp at which the prediction was frozen (about 90 minutes before tipoff). Null for
           backfilled rows (the backtest uses a nominal lock) and for rows made before the lock run existed.
  inj_status   the player's own injury status used as a model input at the lock ("out", "day-to-day", ...), or
               null if the player was not on the report. Player rows only.
  inj_out_share  share of the team's minutes over its last 10 games belonging to teammates listed Out at the
                 lock. Player rows only. Both inj_* columns are the inputs the model saw, not outcomes.

Schema history: 2 = 17 columns. 3 = the four columns above appended. A schema 2 shard is read with the new
columns padded with null, and is rewritten in the new layout the next time it is appended to.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "public" / "data"
LEDGER_DIR = DATA / "ledger"
INDEX_FILE = LEDGER_DIR / "index.json"
SCHEMA = 3
ORIGINS = ("live", "backfilled")

COLUMNS = [
    "date", "game_id", "kind", "stat", "subject_id", "team_id", "opp_id", "model", "model_version",
    "pred", "low", "high", "actual", "margin_pred", "margin_actual", "origin", "made_at",
    "status", "lock_at", "inj_status", "inj_out_share",
]
V2_COLUMN_COUNT = 17  # schema 2 layout: the first 17 columns above
IDX = {c: i for i, c in enumerate(COLUMNS)}


def row_id(r: list[Any]) -> str:
    return f"{r[IDX['game_id']]}|{r[IDX['kind']]}|{r[IDX['stat']]}|{r[IDX['subject_id']]}|{r[IDX['model']]}"


def _r(x: float | None, nd: int = 2) -> float | None:
    if x is None or (isinstance(x, float) and not math.isfinite(x)):
        return None
    return round(float(x), nd)


def player_status(minutes: float | None, actual: float | None) -> str:
    """'dnp' when the player recorded 0 minutes or has no box score line, else 'played'. Limited minutes are played."""
    if actual is None or minutes is None or (isinstance(minutes, float) and not math.isfinite(minutes)) or minutes <= 0:
        return "dnp"
    return "played"


def player_row(date: str, game_id: str, team_id: int, opp_id: int, player_id: int, stat: str, model: str,
               version: str, pred: float, low: float, high: float, actual: float | None, origin: str,
               made_at: str | None, status: str | None = None, lock_at: str | None = None,
               inj_status: str | None = None, inj_out_share: float | None = None) -> list[Any]:
    if status is None:
        status = "played" if actual is not None else "dnp"
    if status == "dnp" and actual is not None:
        raise ValueError("a dnp row cannot carry an actual")
    return [date, str(game_id), "player", stat, int(player_id), int(team_id), int(opp_id), model, version,
            _r(pred), _r(low), _r(high), None if actual is None else int(actual), None, None, origin, made_at,
            status, lock_at, inj_status, _r(inj_out_share, 3)]


def game_row(date: str, game_id: str, home_id: int, away_id: int, model: str, version: str, home_prob: float,
             pred_margin: float, home_score: int | None, away_score: int | None, origin: str,
             made_at: str | None, lock_at: str | None = None) -> list[Any]:
    if home_score is None or away_score is None:
        actual, m_actual = None, None
    else:
        actual, m_actual = int(home_score > away_score), int(home_score - away_score)
    return [date, str(game_id), "game", "win", int(home_id), int(home_id), int(away_id), model, version,
            _r(home_prob, 4), None, None, actual, _r(pred_margin), m_actual, origin, made_at,
            None, lock_at, None, None]


# ---------------------------------------------------------------- storage

def shard_path(origin: str, month: str) -> Path:
    return LEDGER_DIR / origin / f"{month}.json"


def _read_shard(path: Path) -> list[list[Any]]:
    if not path.exists():
        return []
    blob = json.loads(path.read_text())
    cols = blob.get("columns")
    if cols != COLUMNS[:len(cols or [])] or len(cols) not in (V2_COLUMN_COUNT, len(COLUMNS)):
        raise ValueError(f"{path} has a different column layout than ledger.py")
    pad = len(COLUMNS) - len(cols)
    return [r + [None] * pad for r in blob["rows"]] if pad else blob["rows"]


def _write_shard(origin: str, month: str, rows: list[list[Any]]) -> None:
    path = shard_path(origin, month)
    path.parent.mkdir(parents=True, exist_ok=True)
    blob = {"schema": SCHEMA, "origin": origin, "month": month, "columns": COLUMNS, "rows": rows}
    path.write_text(json.dumps(blob, separators=(",", ":")))


def sort_key(r: list[Any]) -> tuple:
    return (r[IDX["date"]], r[IDX["game_id"]], r[IDX["kind"]], r[IDX["stat"]], r[IDX["subject_id"]], r[IDX["model"]])


def months(origin: str) -> list[str]:
    d = LEDGER_DIR / origin
    return sorted(p.stem for p in d.glob("*.json")) if d.exists() else []


def load(origin: str) -> list[list[Any]]:
    rows: list[list[Any]] = []
    for m in months(origin):
        rows.extend(_read_shard(shard_path(origin, m)))
    return rows


def load_game_ids(origin: str) -> set[str]:
    return {r[IDX["game_id"]] for r in load(origin)}


def append_only(origin: str, new_rows: list[list[Any]]) -> int:
    """Add rows whose id is not already present. Existing rows are never touched. Returns rows added."""
    by_month: dict[str, list[list[Any]]] = {}
    for r in new_rows:
        if r[IDX["origin"]] != origin:
            raise ValueError(f"row origin {r[IDX['origin']]!r} does not match ledger {origin!r}")
        by_month.setdefault(r[IDX["date"]][:7], []).append(r)
    added = 0
    for month, rs in by_month.items():
        existing = _read_shard(shard_path(origin, month))
        seen = {row_id(r) for r in existing}
        fresh = []
        for r in rs:
            rid = row_id(r)
            if rid not in seen:
                seen.add(rid)
                fresh.append(r)
        if fresh:
            existing.extend(fresh)
            existing.sort(key=sort_key)
            _write_shard(origin, month, existing)
            added += len(fresh)
    return added


def replace_origin(origin: str, rows: list[list[Any]]) -> None:
    """Rebuild a whole origin from scratch. Only the manual backtest does this, and only for 'backfilled'."""
    if origin != "backfilled":
        raise ValueError("only the backfilled ledger may be rebuilt; live is append only")
    d = LEDGER_DIR / origin
    if d.exists():
        for p in d.glob("*.json"):
            p.unlink()
    by_month: dict[str, list[list[Any]]] = {}
    for r in rows:
        by_month.setdefault(r[IDX["date"]][:7], []).append(r)
    for month, rs in by_month.items():
        rs.sort(key=sort_key)
        _write_shard(origin, month, rs)


def write_index() -> dict[str, Any]:
    shards = []
    for origin in ORIGINS:
        for m in months(origin):
            p = shard_path(origin, m)
            n = len(_read_shard(p))
            shards.append({"origin": origin, "month": m, "rows": n, "bytes": p.stat().st_size,
                           "path": f"ledger/{origin}/{m}.json"})
    idx = {"schema": SCHEMA, "columns": COLUMNS, "shards": shards}
    LEDGER_DIR.mkdir(parents=True, exist_ok=True)
    INDEX_FILE.write_text(json.dumps(idx, separators=(",", ":")))
    return idx


def to_frame(rows: list[list[Any]]) -> pd.DataFrame:
    df = pd.DataFrame(rows, columns=COLUMNS)
    for c in ("pred", "low", "high", "actual", "margin_pred", "margin_actual", "inj_out_share"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    return df


# ---------------------------------------------------------------- migration from schema 1

V1_COLUMNS = [
    "id", "date", "game_id", "kind", "stat", "team_id", "team", "subject_id", "subject",
    "pred", "low", "high", "conf", "base_season", "base_l10",
    "actual", "tol", "result", "margin_pred", "margin_actual", "model", "origin", "made_at",
]


def migrate_v1_rows(v1_rows: list[list[Any]], teams: pd.DataFrame, model: str = "baseline") -> list[list[Any]]:
    """Convert schema 1 rows to schema 2. Raw pred, interval, actual, margin, model version and origin carry over.

    Dropped on purpose: tol, result, conf, base_* (all derivable), and names (they live in entities.json).
    Schema 1 did not store the opponent or, for games, the home team, so both come from the games cache.
    The old model name becomes model_version, and every old row is a baseline row.
    """
    ix = {c: i for i, c in enumerate(V1_COLUMNS)}
    sides = teams.set_index("game_id")[["home_id", "away_id"]].to_dict("index")
    out = []
    for r in v1_rows:
        gid = str(r[ix["game_id"]])
        s = sides[gid]
        if r[ix["kind"]] == "game":
            home, away = int(s["home_id"]), int(s["away_id"])
            out.append([r[ix["date"]], gid, "game", "win", home, home, away, model, r[ix["model"]],
                        r[ix["pred"]], None, None, r[ix["actual"]], r[ix["margin_pred"]], r[ix["margin_actual"]],
                        r[ix["origin"]], r[ix["made_at"]], None, None, None, None])
        else:
            tid = int(r[ix["team_id"]])
            opp = int(s["away_id"]) if tid == int(s["home_id"]) else int(s["home_id"])
            out.append([r[ix["date"]], gid, "player", r[ix["stat"]], int(r[ix["subject_id"]]), tid, opp, model,
                        r[ix["model"]], r[ix["pred"]], r[ix["low"]], r[ix["high"]], r[ix["actual"]], None, None,
                        r[ix["origin"]], r[ix["made_at"]],
                        "played" if r[ix["actual"]] is not None else "dnp", None, None, None])
    return out


def sanitize(obj: Any) -> Any:
    """JSON has no NaN. Replace non-finite floats with None so the UI never sees invalid JSON."""
    if isinstance(obj, float) and not math.isfinite(obj):
        return None
    if isinstance(obj, dict):
        return {k: sanitize(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize(v) for v in obj]
    return obj
