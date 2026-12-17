"""Nightly pipeline. Usage:

    python -m pipeline.run                 # ingest, grade, predict, write public/data/*
    python -m pipeline.run --backtest      # rebuild public/data/ledger.backfilled.json (manual, not nightly)

Order matters: grade yesterday's stored predictions BEFORE writing new ones, and never rewrite
a prediction that already exists. Predictions are only made for games that have not tipped off.
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from . import espn, ingest, ledger, predict

log = logging.getLogger("pipeline.run")
ET = ZoneInfo("America/New_York")
DATA = ledger.DATA
PRED_DIR = DATA / "predictions"
BACKTEST_START = "2026-10-01"  # first date of the walk-forward backtest window (2026-27 season)


def now_utc() -> datetime:
    return datetime.now(timezone.utc).replace(microsecond=0)


def write_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(ledger.sanitize(obj), separators=(",", ":")))


def parse_game(ev: dict[str, Any], date_et: str) -> dict[str, Any] | None:
    comp = ev["competitions"][0]
    sides = {c["homeAway"]: c for c in comp["competitors"]}
    if "home" not in sides or "away" not in sides:
        return None

    def team(c: dict[str, Any]) -> dict[str, Any]:
        t = c["team"]
        score = c.get("score")
        return {"id": int(t["id"]), "abbr": t.get("abbreviation"), "name": t.get("displayName"),
                "logo": t.get("logo"), "score": int(score) if score not in (None, "") and ev["status"]["type"]["state"] != "pre" else None}

    st = ev["status"]
    return {
        "id": ev["id"], "date": date_et, "tipoff_utc": ev["date"], "season": int(ev.get("season", {}).get("year", 0)),
        "season_type": int(ev.get("season", {}).get("type", 0)),
        "state": st["type"]["state"], "status": st["type"].get("shortDetail"),
        "period": st.get("period"), "clock": st.get("displayClock"),
        "home": team(sides["home"]), "away": team(sides["away"]),
    }


def fetch_schedule(today: date) -> tuple[list[dict[str, Any]], bool]:
    games: list[dict[str, Any]] = []
    ok = True
    for offset in range(-3, 8):
        d = today + timedelta(days=offset)
        sb = espn.scoreboard(d.strftime("%Y%m%d"))
        if sb is None:
            ok = False
            continue
        for ev in sb.get("events", []):
            g = parse_game(ev, d.isoformat())
            if g:
                games.append(g)
    return games, ok


def out_players(game_id: str) -> set[int]:
    """Players ESPN lists as Out for this game. Missing data means nobody is excluded."""
    summ = espn.summary(game_id)
    out: set[int] = set()
    for blk in (summ or {}).get("injuries", []) or []:
        for inj in blk.get("injuries", []):
            if str(inj.get("status", "")).lower() == "out":
                try:
                    out.add(int(inj["athlete"]["id"]))
                except (KeyError, ValueError, TypeError):
                    continue
    return out


def load_prediction_files() -> dict[str, list[dict[str, Any]]]:
    files = {}
    for p in sorted(PRED_DIR.glob("*.json")):
        files[p.stem] = json.loads(p.read_text())["games"]
    return files


def write_accuracy() -> dict[str, Any]:
    live = ledger.load(ledger.LIVE_FILE)
    back = ledger.load(ledger.BACKFILL_FILE)
    acc = {
        "generated_at": now_utc().isoformat(),
        "note": "Computed from the ledger files only. 'live' rows were made before tipoff by the nightly run. "
                "'backfilled' rows are a walk-forward backtest and are never mixed into the live record.",
        "live": ledger.accuracy_section(live),
        "backfilled": ledger.accuracy_section(back),
    }
    write_json(DATA / "accuracy.json", acc)
    return acc


def run_backtest(since: str) -> None:
    teams, players = ingest.load_cache()
    rows = predict.backtest_rows(teams, players, since)
    ledger.save(ledger.BACKFILL_FILE, rows, {"origin": "backfilled", "window_from": since,
                                             "generated_at": now_utc().isoformat()})
    acc = write_accuracy()
    log.info("backtest rows: %d (%s -> %s)", len(rows), acc["backfilled"]["from"], acc["backfilled"]["to"])


def run_nightly() -> int:
    t0 = time.perf_counter()
    started = now_utc()
    today = started.astimezone(ET).date()
    errors: list[str] = []
    meta: dict[str, Any] = {"started_at": started.isoformat(), "source": "ESPN site API (unofficial)"}

    # 1. ingest final games (re-scan the last few days to pick up late stat corrections and missed games)
    teams, _ = ingest.load_cache()
    last = date.fromisoformat(teams["date"].max()) if len(teams) else date(2025, 10, 1)
    istats = ingest.ingest(last - timedelta(days=3), today)
    meta["ingest"] = istats
    teams, players = ingest.load_cache()
    meta["cache_games"], meta["cache_player_rows"] = int(len(teams)), int(len(players))
    log.info("ingest: %s", istats)

    # 2. schedule
    games, sched_ok = fetch_schedule(today)
    if sched_ok:
        write_json(DATA / "schedule.json", {"generated_at": started.isoformat(), "today_et": today.isoformat(), "games": games})
    else:
        errors.append("schedule fetch incomplete; kept previous schedule.json where present")
        if not (DATA / "schedule.json").exists():
            write_json(DATA / "schedule.json", {"generated_at": started.isoformat(), "today_et": today.isoformat(), "games": games, "partial": True})
    meta["schedule_ok"] = sched_ok

    # 3. grade stored predictions whose games are now final (append only, live origin)
    stored = load_prediction_files()
    all_records = [g for gs in stored.values() for g in gs]
    graded = predict.rows_from_records(all_records, teams, players, origin="live")
    added = ledger.append_only(ledger.LIVE_FILE, graded, {"origin": "live"})
    meta["graded_rows_added"] = added
    log.info("ledger: %d new live rows", added)

    # 4. predict games that have not tipped off, only if no prediction exists yet
    have = {g["game_id"] for g in all_records}
    horizon = {today.isoformat(), (today + timedelta(days=1)).isoformat()}
    upcoming = [g for g in games if g["state"] == "pre" and g["date"] in horizon and g["id"] not in have
                and g["tipoff_utc"] > started.strftime("%Y-%m-%dT%H:%MZ") and g["season_type"] in ingest.KEEP_SEASON_TYPES]
    new_records: list[dict[str, Any]] = []
    if upcoming:
        outs = {g["id"]: out_players(g["id"]) for g in upcoming}
        new_records = predict.upcoming_records(teams, players, upcoming, outs, now_utc().isoformat())
        for d in sorted({r["date"] for r in new_records}):
            path = PRED_DIR / f"{d}.json"
            existing = json.loads(path.read_text())["games"] if path.exists() else []
            merged = existing + [r for r in new_records if r["date"] == d]
            write_json(path, {"date": d, "games": merged})
    meta["predictions_made"] = {"games": len(new_records), "player_lines": sum(len(r["players"]) * 3 for r in new_records)}

    # 5. aggregates, straight from the ledger files
    acc = write_accuracy()
    meta["live_record"] = acc["live"]["games"]["record"]

    meta["runtime_s"] = round(time.perf_counter() - t0, 1)
    meta["finished_at"] = now_utc().isoformat()
    meta["errors"] = errors
    write_json(DATA / "meta.json", meta)
    log.info("done in %.1fs: %s", meta["runtime_s"], {k: meta[k] for k in ("graded_rows_added", "predictions_made")})
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--since", default=BACKTEST_START)
    args = ap.parse_args()
    if args.backtest:
        run_backtest(args.since)
        return 0
    return run_nightly()


if __name__ == "__main__":
    sys.exit(main())
