"""Injury status log. Status fields only: no commentary text from any source is stored or republished.

Source for live logging: the ESPN site API injuries endpoint (unofficial). Each fetch is normalised to rows
    fetched_at, player_id, team_id, status, source
and appended to a small delta log (pipeline/cache/injury_log.csv.gz). A row is written only when a player's
status changed since the last row for that player, and a player who drops off the report gets an explicit
"available" row. A separate snapshot list (pipeline/cache/injury_snapshots.csv) records every fetch, so
"nobody listed" can be told apart from "never looked".

Point in time: state_at(log, ts) is the latest row per player with fetched_at <= ts. Nothing later is read.

Status codes (ordinal, used as a model feature):
    0 available   1 probable   2 questionable / day-to-day   3 doubtful   4 out
ESPN publishes "Out" and "Day-To-Day". Day-To-Day is mapped to the questionable bucket. This is a coarser
scale than the official NBA report, and the two are not identical. See Known limitations.
"""

from __future__ import annotations

import bisect
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

from . import espn

log = logging.getLogger("pipeline.injuries")

CACHE = Path(__file__).parent / "cache"
LOG_FILE = CACHE / "injury_log.csv.gz"
SNAP_FILE = CACHE / "injury_snapshots.csv"
LOG_COLS = ["fetched_at", "player_id", "team_id", "status", "source"]
SNAP_COLS = ["fetched_at", "source", "n_listed", "n_changed"]

STATUS_CODE = {"available": 0, "probable": 1, "questionable": 2, "day-to-day": 2, "doubtful": 3, "out": 4}
# Probability a listed player plays, used only to weight "minutes at risk" in the teammate feature.
# ESPN only ever reports two levels, Out and Day-To-Day. The official report has five. Training and the backtest
# collapse the official five onto ESPN's two so live inputs and backtest inputs are the same variable.
TWO_LEVEL = {"out": "out", "doubtful": "day-to-day", "questionable": "day-to-day", "probable": "day-to-day",
             "day-to-day": "day-to-day"}
P_OUT = {0: 0.0, 1: 0.05, 2: 0.5, 3: 0.85, 4: 1.0}
_ID = re.compile(r"/id/(\d+)")


def norm_status(raw: str | None) -> str | None:
    s = str(raw or "").strip().lower().replace("_", "-").replace(" ", "-")
    if s in ("day-to-day", "dtd"):
        return "day-to-day"
    if s in ("out", "out-for-season", "suspension", "suspended"):
        return "out"
    if s in STATUS_CODE:
        return s
    return None


def two_level(status: str | None) -> str | None:
    """Official five-level status to ESPN's two-level scale. 'available' or unknown stays None (not listed)."""
    return TWO_LEVEL.get(status or "")


def code(status: str | None) -> int:
    return STATUS_CODE.get(status or "available", 0)


def _athlete_id(inj: dict[str, Any]) -> int | None:
    ath = inj.get("athlete") or {}
    if ath.get("id"):
        return int(ath["id"])
    for link in ath.get("links", []) or []:
        m = _ID.search(str(link.get("href", "")))
        if m and "playercard" in (link.get("rel") or []):
            return int(m.group(1))
    for link in ath.get("links", []) or []:
        m = _ID.search(str(link.get("href", "")))
        if m:
            return int(m.group(1))
    return None


def normalize(raw: dict[str, Any], fetched_at: str) -> list[dict[str, Any]]:
    """ESPN injuries payload -> status rows. Everything except ids and status is dropped on purpose."""
    rows: list[dict[str, Any]] = []
    for blk in raw.get("injuries", []) or []:
        for inj in blk.get("injuries", []) or []:
            status = norm_status(inj.get("status"))
            pid = _athlete_id(inj)
            tid = (inj.get("athlete") or {}).get("team", {}).get("id") or blk.get("id")
            if status is None or pid is None or tid is None:
                continue
            rows.append({"fetched_at": fetched_at, "player_id": int(pid), "team_id": int(tid), "status": status, "source": "espn"})
    return rows


def fetch(fetched_at: str | None = None) -> tuple[list[dict[str, Any]], bool]:
    """(rows, ok). ok is False when the endpoint failed, in which case nothing may be logged or inferred."""
    raw = espn.get_json("injuries")
    if not raw or "injuries" not in raw:
        return [], False
    return normalize(raw, fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")), True


# ------------------------------------------------------------------ log storage

def load_log(path: Path = LOG_FILE) -> pd.DataFrame:
    if path.exists():
        return pd.read_csv(path, dtype={"status": str, "source": str, "fetched_at": str})
    return pd.DataFrame(columns=LOG_COLS)


def load_snapshots(path: Path = SNAP_FILE) -> pd.DataFrame:
    if path.exists():
        return pd.read_csv(path, dtype={"fetched_at": str, "source": str})
    return pd.DataFrame(columns=SNAP_COLS)


def current_state(log_df: pd.DataFrame, ts: str | None = None) -> pd.DataFrame:
    """Latest row per player at or before ts (all rows if ts is None). Players last marked available are kept."""
    d = log_df if ts is None else log_df[log_df["fetched_at"] <= ts]
    if d.empty:
        return d.iloc[0:0]
    return d.sort_values("fetched_at", kind="stable").groupby("player_id", sort=False).tail(1)


def state_at(log_df: pd.DataFrame, ts: str) -> pd.DataFrame:
    """Players with a non-available status at ts, from rows with fetched_at <= ts only."""
    s = current_state(log_df, ts)
    return s[s["status"] != "available"].reset_index(drop=True)


def last_snapshot_before(snaps: pd.DataFrame, ts: str) -> str | None:
    d = snaps[snaps["fetched_at"] <= ts]
    return str(d["fetched_at"].max()) if len(d) else None


def diff_rows(rows: list[dict[str, Any]], log_df: pd.DataFrame, fetched_at: str, source: str = "espn") -> list[dict[str, Any]]:
    """Rows to append: changed statuses, plus 'available' for players who were listed before and are gone now."""
    prev = current_state(log_df[log_df["source"] == source] if len(log_df) else log_df)
    prev_status = dict(zip(prev["player_id"], prev["status"])) if len(prev) else {}
    prev_team = dict(zip(prev["player_id"], prev["team_id"])) if len(prev) else {}
    seen = set()
    out = []
    for r in rows:
        seen.add(r["player_id"])
        if prev_status.get(r["player_id"], "available") != r["status"]:
            out.append(r)
    for pid, st in prev_status.items():
        if pid not in seen and st != "available":
            out.append({"fetched_at": fetched_at, "player_id": int(pid), "team_id": int(prev_team[pid]), "status": "available", "source": source})
    return out


def record_snapshot(rows: list[dict[str, Any]], fetched_at: str, source: str = "espn",
                    log_path: Path = LOG_FILE, snap_path: Path = SNAP_FILE, skip_unchanged: bool = False) -> dict[str, Any]:
    """Append one snapshot to the delta log. Safe to call repeatedly: an unchanged report adds only a snapshot line.

    skip_unchanged: the half-hourly lock check uses this so that a look that found nothing new writes nothing
    (the state at any later time is still exact, because the delta log already holds every change we have seen)."""
    log_df = load_log(log_path)
    new = diff_rows(rows, log_df, fetched_at, source)
    if not new and skip_unchanged:
        return {"listed": len(rows), "changed": 0, "written": False}
    if new:
        merged = pd.concat([log_df, pd.DataFrame(new, columns=LOG_COLS)], ignore_index=True)
        log_path.parent.mkdir(parents=True, exist_ok=True)
        merged.sort_values(["fetched_at", "player_id"], kind="stable").to_csv(log_path, index=False)
    snaps = load_snapshots(snap_path)
    snaps = pd.concat([snaps, pd.DataFrame([{"fetched_at": fetched_at, "source": source, "n_listed": len(rows), "n_changed": len(new)}])],
                      ignore_index=True)
    snap_path.parent.mkdir(parents=True, exist_ok=True)
    snaps.to_csv(snap_path, index=False)
    return {"listed": len(rows), "changed": len(new), "written": True}


def snapshot_now(fetched_at: str | None = None, skip_unchanged: bool = False) -> dict[str, Any]:
    """Fetch ESPN injuries and log them. On failure nothing is written and the old log stays the truth."""
    ts = fetched_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    rows, ok = fetch(ts)
    if not ok:
        return {"ok": False, "fetched_at": ts, "listed": 0, "changed": 0, "written": False}
    return {"ok": True, "fetched_at": ts, **record_snapshot(rows, ts, skip_unchanged=skip_unchanged)}


# ------------------------------------------------------------------ point-in-time state per game

LOCK_MINUTES = 90  # nominal lock used by the backtest: tipoff minus this. Live lock runs record the real time.


def iso(ts: Any) -> str:
    return pd.Timestamp(ts).tz_convert("UTC").strftime("%Y-%m-%dT%H:%M:%SZ") if pd.Timestamp(ts).tzinfo else \
        pd.Timestamp(ts, tz="UTC").strftime("%Y-%m-%dT%H:%M:%SZ")


def nominal_lock(tipoff_utc: str, minutes: int = LOCK_MINUTES) -> str:
    return iso(pd.Timestamp(tipoff_utc, tz="UTC") - pd.Timedelta(minutes=minutes))


def active_source(snaps: pd.DataFrame, ts: str) -> str | None:
    """The source of the most recent snapshot at or before ts. Sources are never mixed within one lookup."""
    d = snaps[snaps["fetched_at"] <= ts]
    return str(d.sort_values("fetched_at", kind="stable").iloc[-1]["source"]) if len(d) else None


def state_for(log_df: pd.DataFrame, snaps: pd.DataFrame, ts: str) -> pd.DataFrame:
    """Non-available players at ts from the one source that was being logged at ts. Empty if nothing was logged yet."""
    src = active_source(snaps, ts)
    if src is None:
        return log_df.iloc[0:0]
    return state_at(log_df[log_df["source"] == src], ts)


def game_states(log_df: pd.DataFrame, snaps: pd.DataFrame, games: pd.DataFrame, minutes: int = LOCK_MINUTES) -> pd.DataFrame:
    """Per game, the non-available players on either team at the nominal lock (tipoff - minutes).

    Returns game_id, player_id, team_id, status, code, asof. `asof` is the last snapshot of the active source
    at or before the lock. Only log rows with fetched_at <= the lock are read, so nothing after the lock can
    leak in. Games with no snapshot before their lock get no rows. games needs game_id, tipoff_utc, home_id, away_id.
    """
    cols = ["game_id", "player_id", "team_id", "status", "code", "asof"]
    if log_df.empty or snaps.empty:
        return pd.DataFrame(columns=cols)
    g = games[["game_id", "tipoff_utc", "home_id", "away_id"]].copy()
    g["lock"] = [nominal_lock(t, minutes) for t in g["tipoff_utc"]]
    g = g.sort_values("lock")
    snaps = snaps.sort_values("fetched_at", kind="stable")
    snap_t, snap_src = snaps["fetched_at"].tolist(), snaps["source"].tolist()
    out: list[dict[str, Any]] = []
    for src in sorted(set(snap_src)):
        src_t = [t for t, s_ in zip(snap_t, snap_src) if s_ == src]
        sub = log_df[log_df["source"] == src].sort_values("fetched_at", kind="stable")
        ev_t = sub["fetched_at"].tolist()
        ev = list(zip(sub["player_id"].tolist(), sub["team_id"].tolist(), sub["status"].tolist()))
        state: dict[int, tuple[int, str]] = {}
        i = 0
        for r in g.itertuples(index=False):
            while i < len(ev) and ev_t[i] <= r.lock:
                pid, tid, st = ev[i]
                state[pid] = (tid, st)
                i += 1
            k = bisect.bisect_right(snap_t, r.lock)
            if k == 0 or snap_src[k - 1] != src:
                continue
            asof = src_t[bisect.bisect_right(src_t, r.lock) - 1]
            for pid, (tid, st) in state.items():
                if st != "available" and tid in (r.home_id, r.away_id):
                    out.append({"game_id": r.game_id, "player_id": pid, "team_id": tid, "status": st, "code": code(st), "asof": asof})
    return pd.DataFrame(out, columns=cols)


def live_states(log_df: pd.DataFrame, snaps: pd.DataFrame, upcoming: list[dict[str, Any]], lock_at: str) -> pd.DataFrame:
    """The same shape as game_states, for the games a lock run is about to freeze. The lock time is the real
    clock time of the run, and only rows with fetched_at <= lock_at are read."""
    cols = ["game_id", "player_id", "team_id", "status", "code", "asof"]
    src = active_source(snaps, lock_at) if len(snaps) else None
    if src is None:
        return pd.DataFrame(columns=cols)
    st = state_at(log_df[log_df["source"] == src], lock_at)
    asof = snaps[(snaps["source"] == src) & (snaps["fetched_at"] <= lock_at)]["fetched_at"].max()
    rows = []
    for g in upcoming:
        mine = st[st["team_id"].isin([g["home"]["id"], g["away"]["id"]])]
        for r in mine.itertuples(index=False):
            rows.append({"game_id": str(g["id"]), "player_id": int(r.player_id), "team_id": int(r.team_id),
                         "status": r.status, "code": code(r.status), "asof": asof})
    return pd.DataFrame(rows, columns=cols)
