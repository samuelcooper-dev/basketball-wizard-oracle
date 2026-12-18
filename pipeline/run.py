"""Nightly pipeline. Usage:

    python -m pipeline.run                 # ingest, grade, predict with all three models, write public/data/*
    python -m pipeline.run --backtest      # rebuild the backfilled ledger and the learning curve (manual, not nightly)
    python -m pipeline.run --migrate-v1    # one-shot: convert schema 1 files to schema 2 (no-op when already done)
    python -m pipeline.run --lock-check    # lock workflow, cheap: log injuries, say whether any game is due to be locked
    python -m pipeline.run --lock          # lock workflow: freeze predictions for games tipping off within ~2 hours

The nightly run ingests, grades and logs injuries. It does not make predictions. Predictions are made by the lock
run, once per game, about 90 to 120 minutes before tipoff, with the injury report as it stands then, and the real
lock timestamp is stored with them.

Order matters: grade stored predictions BEFORE writing new ones, and never rewrite a prediction that
already exists. Predictions are only made for games that have not tipped off. A model that is missing
from a stored prediction for a game that has not tipped off yet can be added; nothing is replaced.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pandas as pd

from . import aggregates, backtest, calibration, espn, grading, ingest, injuries, injury_hist, ledger, limitations, predict
from . import models as M

log = logging.getLogger("pipeline.run")
ET = ZoneInfo("America/New_York")
DATA = ledger.DATA
PRED_DIR = DATA / "predictions"
PRED_SCHEMA = 3   # 3 adds lock_at, inj_out_share and players[].inj to each record; schema 2 files still load
STAMP = "%Y-%m-%dT%H:%M:%SZ"
# A game is locked by the first lock run that finds it tipping off within LOCK_WITHIN_MIN minutes, and never
# later than LOCK_NOT_AFTER_MIN minutes before tipoff. With a run every 30 minutes the lock lands 90 to 120 minutes
# out when the schedule runs on time, and later when GitHub starts a run late.
LOCK_WITHIN_MIN = 125
LOCK_NOT_AFTER_MIN = 15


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


def fetch_schedule(today: date, offsets: range = range(-3, 8)) -> tuple[list[dict[str, Any]], bool]:
    games: list[dict[str, Any]] = []
    ok = True
    for offset in offsets:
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


# ---------------------------------------------------------------- prediction files

def load_prediction_files() -> dict[str, list[dict[str, Any]]]:
    """{date: [records]} in schema 2. Schema 1 records are wrapped as baseline-only on the way in."""
    files = {}
    for p in sorted(PRED_DIR.glob("*.json")):
        files[p.stem] = [predict.migrate_record_v1(r) if "game_model" in r else r for r in json.loads(p.read_text())["games"]]
    return files


def save_prediction_file(d: str, records: list[dict[str, Any]]) -> None:
    write_json(PRED_DIR / f"{d}.json", {"schema": PRED_SCHEMA, "date": d, "games": records})


# ---------------------------------------------------------------- outputs

def write_entities(teams: Any, players: Any, games: list[dict[str, Any]]) -> None:
    """Names live here once, so the ledger and aggregates can stay id only."""
    ts: dict[int, dict[str, Any]] = {}
    for r in teams.itertuples(index=False):
        ts[int(r.home_id)] = {"abbr": r.home_abbr}
        ts[int(r.away_id)] = {"abbr": r.away_abbr}
    for g in games:
        for side in ("home", "away"):
            t = g[side]
            ts[t["id"]] = {"abbr": t["abbr"], "name": t["name"], "logo": t["logo"]}
    names = players.drop_duplicates("player_id", keep="last").set_index("player_id")["name"]
    write_json(DATA / "entities.json", {"teams": {str(k): v for k, v in ts.items()},
                                        "players": {str(int(k)): v for k, v in names.items()}})


def _read_json(path: Path) -> dict[str, Any] | None:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return None


def write_outputs() -> dict[str, Any]:
    """accuracy.json (per model, own rows) and versus.json (all models, common rows), from the ledger only."""
    cfg = grading.load_tolerances()
    vcfg = backtest.CONFIG
    rows = {o: ledger.load(o) for o in ledger.ORIGINS}
    stamp = now_utc().isoformat()
    note = ("Computed from the ledger files only. 'live' rows were frozen before tipoff by a lock run, with the lock time stored. "
            "'backfilled' rows are a walk-forward backtest and are never mixed into the live record. "
            "Wins and losses are computed from config/tolerances.json at build time.")
    acc = {"generated_at": stamp, "note": note, "tolerances": cfg, **{o: aggregates.accuracy(rows[o], cfg) for o in ledger.ORIGINS}}
    write_json(DATA / "accuracy.json", acc)
    ver = {"generated_at": stamp, "note": note, "min_graded_for_claim": vcfg["min_graded_for_claim"],
           "models": {m: {"game_version": M.VERSIONS[m][0], "player_version": M.VERSIONS[m][1]} for m in M.MODEL_IDS},
           **{o: aggregates.versus(rows[o], vcfg["min_graded_for_claim"], vcfg["rolling_days"]) for o in ledger.ORIGINS}}
    write_json(DATA / "versus.json", ver)
    write_json(DATA / "limitations.json", {"generated_at": stamp, **limitations.build(ver, _read_json(DATA / "calibration.json"), _read_json(DATA / "ablation.json"))})
    ledger.write_index()
    return {"accuracy": acc, "versus": ver}


# ---------------------------------------------------------------- one-shot migration

def migrate_v1() -> None:
    old = DATA / "ledger.backfilled.json"
    if not old.exists():
        log.info("no schema 1 ledger found; nothing to migrate")
    else:
        teams, _ = ingest.load_cache()
        blob = json.loads(old.read_text())
        if blob.get("columns") != ledger.V1_COLUMNS:
            raise ValueError("unexpected schema 1 column layout")
        rows = ledger.migrate_v1_rows(blob["rows"], teams)
        ledger.replace_origin("backfilled", rows)
        old.unlink()
        log.info("migrated %d backfilled rows to schema 2 shards", len(rows))
    for d, recs in load_prediction_files().items():
        save_prediction_file(d, recs)
    ledger.write_index()


# ---------------------------------------------------------------- injury state and storing predictions

def injury_state(teams: Any, upcoming: list[dict[str, Any]] | None = None, lock_at: str | None = None) -> pd.DataFrame:
    """Point-in-time injury state for every cached game at its nominal lock (official report if there was one, else the
    ESPN log), plus, for the games being locked now, the ESPN log at the real lock time."""
    log_df, snaps = injuries.load_log(), injuries.load_snapshots()
    past = injury_hist.combined_states(teams, log_df, snaps)
    if not upcoming:
        return past
    live = injuries.live_states(log_df, snaps, upcoming, lock_at or now_utc().strftime(STAMP))
    return pd.concat([past, live], ignore_index=True) if len(live) else past


def store_fresh(stored: dict[str, list[dict[str, Any]]], have: dict[str, dict[str, Any]],
                fresh: list[dict[str, Any]]) -> tuple[int, int]:
    """Write new records, and add missing models to stored ones. Nothing stored is replaced. (games made, models added)"""
    by_date: dict[str, list[dict[str, Any]]] = {}
    made = added = 0
    for rec in fresh:
        if rec["game_id"] in have:
            added += len(predict.merge_missing_models(have[rec["game_id"]], rec))
        else:
            by_date.setdefault(rec["date"], []).append(rec)
            made += 1
    for d, new in by_date.items():
        stored.setdefault(d, []).extend(new)
    for d in sorted(set(by_date) | {have[r["game_id"]]["date"] for r in fresh if r["game_id"] in have}):
        save_prediction_file(d, stored[d])
    return made, added


# ---------------------------------------------------------------- lock runs

def minutes_to_tipoff(g: dict[str, Any], now: datetime) -> float:
    return (pd.Timestamp(g["tipoff_utc"]) - pd.Timestamp(now)).total_seconds() / 60.0


def lock_due(games: list[dict[str, Any]], have: dict[str, dict[str, Any]], now: datetime) -> list[dict[str, Any]]:
    """Games not yet started that tip off within the lock window and still need a prediction (or a model)."""
    return [g for g in games
            if g["state"] == "pre" and g["season_type"] in ingest.KEEP_SEASON_TYPES
            and LOCK_NOT_AFTER_MIN < minutes_to_tipoff(g, now) <= LOCK_WITHIN_MIN
            and (g["id"] not in have or set(M.MODEL_IDS) - set(have[g["id"]]["models"]))]


def _lock_context(now: datetime) -> tuple[date, bool, dict[str, list[dict[str, Any]]], dict[str, dict[str, Any]], list[dict[str, Any]]]:
    today = now.astimezone(ET).date()
    games, ok = fetch_schedule(today, range(0, 2))
    stored = load_prediction_files()
    have = {r["game_id"]: r for gs in stored.values() for r in gs}
    return today, ok, stored, have, lock_due(games, have, now)


def _github_output(key: str, value: str) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{key}={value}\n")


def run_lock_check() -> int:
    """Cheap half hourly step: log any injury change, and say whether a lock run is needed. No model code runs."""
    now = now_utc()
    today, ok, _, _, due = _lock_context(now)
    snap = injuries.snapshot_now(skip_unchanged=not due)
    log.info("lock check: schedule_ok=%s due=%s injuries=%s", ok, [g["id"] for g in due], snap)
    _github_output("due", "true" if due else "false")
    return 0


def run_lock() -> int:
    """Freeze predictions for every game that is due. The real clock time of the run is the lock."""
    t0 = time.perf_counter()
    now = now_utc()
    today, ok, stored, have, due = _lock_context(now)
    if not due:
        log.info("lock: nothing due")
        return 0
    snap = injuries.snapshot_now()
    lock_at = now_utc().strftime(STAMP)
    teams, players = ingest.load_cache()
    inj = injury_state(teams, due, lock_at)
    outs = {g["id"]: out_players(g["id"]) for g in due}
    t_pred = time.perf_counter()
    final = teams.set_index("game_id")
    cals = calibration.live_calibrators(calibration.load_hist(), calibration.live_history(stored, final), M.MODEL_IDS, today.isoformat())
    fresh = predict.upcoming_records(teams, players, due, outs, lock_at, today.isoformat(), inj, lock_at, cals)
    made, added = store_fresh(stored, have, fresh)
    entry = {"lock_at": lock_at, "games": [g["id"] for g in due],
             "minutes_to_tipoff": [round(minutes_to_tipoff(g, now), 1) for g in due],
             "injury_snapshot_ok": bool(snap.get("ok")), "injuries_listed": snap.get("listed"),
             "games_made": made, "models_added_to_stored": added,
             "predict_seconds": round(time.perf_counter() - t_pred, 1), "runtime_s": round(time.perf_counter() - t0, 1)}
    runs_path = DATA / "lock_runs.json"
    runs = json.loads(runs_path.read_text())["runs"] if runs_path.exists() else []
    write_json(runs_path, {"note": "One entry per lock run that froze at least one game. Times are real clock times.",
                           "runs": runs + [entry]})
    log.info("lock done: %s", entry)
    return 0


# ---------------------------------------------------------------- backtest

def run_backtest(since: str, with_curve: bool, refresh_calib: bool = False) -> None:
    t0 = time.perf_counter()
    teams, players = ingest.load_cache()
    inj = injury_state(teams)
    f = predict.build_frames(teams, players, inj=inj)
    refit = backtest.CONFIG["refit_days"]
    wf = backtest.walk_forward(f, since, refit)
    cal_report = backtest.calibrate(f, wf, since, refit, backtest.CONFIG["calibration"], refresh=refresh_calib)
    write_json(DATA / "calibration.json", {
        "generated_at": now_utc().isoformat(), "window_from": since, "method": "platt",
        "note": "Walk-forward Platt scaling of game win probabilities. For a game on date D the calibrator is fitted on raw "
                "out-of-sample probabilities for games strictly before D (a burn-in period before the window, then the window itself "
                "as it unfolds), never on the period being scored. Reliability is picked-side: confidence is max(p, 1-p) and hit "
                "means the picked side won. Isotonic is shown for comparison only and is not used. Backtest numbers, not a live record.",
        "models": cal_report})
    rows = backtest.ledger_rows(f, wf)
    ledger.replace_origin("backfilled", rows)
    walk_s = time.perf_counter() - t0
    info: dict[str, Any] = {"generated_at": now_utc().isoformat(), "window_from": since, "refit_days": refit,
                            "rows": len(rows), "walk_forward_seconds": round(walk_s, 1),
                            "injury_features": True, "injury_rows": int(len(inj)),
                            "fit_seconds": {n: wf[n]["fit_seconds"] for n in M.MODEL_IDS},
                            "versions": {n: [M.VERSIONS[n][0] + calibration.SUFFIX, M.VERSIONS[n][1]] for n in M.MODEL_IDS}}
    if with_curve:
        v = backtest.CONFIG["learning_curve"]
        lc = backtest.learning_curve(f, v["test_from"], v["test_to"], v["sizes_in_months"])
        write_json(DATA / "learning_curve.json", {"generated_at": now_utc().isoformat(), **lc})
        info["learning_curve_seconds"] = round(time.perf_counter() - t0 - walk_s, 1)
    write_json(DATA / "backtest.json", info)
    write_outputs()
    log.info("backtest done in %.0fs: %s", time.perf_counter() - t0, info)


def run_learning_curve() -> None:
    """Re-run only the learning curve (the backtest ledger is untouched)."""
    t0 = time.perf_counter()
    teams, players = ingest.load_cache()
    f = predict.build_frames(teams, players, inj=injury_state(teams))
    v = backtest.CONFIG["learning_curve"]
    lc = backtest.learning_curve(f, v["test_from"], v["test_to"], v["sizes_in_months"])
    write_json(DATA / "learning_curve.json", {"generated_at": now_utc().isoformat(), **lc})
    log.info("learning curve done in %.0fs", time.perf_counter() - t0)


def run_ablation(since: str) -> None:
    from . import ablation
    teams, players = ingest.load_cache()
    f = predict.build_frames(teams, players, inj=injury_state(teams))
    res = ablation.run(f, since, backtest.CONFIG["refit_days"])
    write_json(DATA / "ablation.json", {"generated_at": now_utc().isoformat(), **res})
    log.info("ablation done in %.0fs", res["seconds"]["total"])


# ---------------------------------------------------------------- nightly

def run_nightly() -> int:
    t0 = time.perf_counter()
    started = now_utc()
    today = started.astimezone(ET).date()
    errors: list[str] = []
    meta: dict[str, Any] = {"started_at": started.isoformat(), "source": "ESPN site API (unofficial)",
                            "models": {n: list(M.VERSIONS[n]) for n in M.MODEL_IDS}}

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

    # 3. grade stored predictions whose games are now final (append only, live origin, every model)
    stored = load_prediction_files()
    all_records = [g for gs in stored.values() for g in gs]
    graded = predict.rows_from_records(all_records, teams, players, origin="live")
    added = ledger.append_only("live", graded)
    meta["graded_rows_added"] = added
    log.info("ledger: %d new live rows", added)

    # 4. log the injury report (status rows only). Predictions are not made here: the lock runs freeze them
    #    about 90 to 120 minutes before tipoff, with the report as it stands then.
    try:
        meta["injury_snapshot"] = injuries.snapshot_now()
    except Exception as e:  # a failed fetch must never stop grading
        errors.append(f"injury snapshot failed: {e!r}")
    have = {r["game_id"] for r in all_records}
    meta["started_without_a_locked_prediction"] = sum(
        1 for g in games if g["state"] != "pre" and g["date"] >= (today - timedelta(days=3)).isoformat()
        and g["season_type"] in ingest.KEEP_SEASON_TYPES and g["id"] not in have)

    # 5. aggregates and names, straight from the ledger files
    write_entities(teams, players, games)
    out = write_outputs()
    meta["live_rows"] = out["accuracy"]["live"]["rows"]

    meta["runtime_s"] = round(time.perf_counter() - t0, 1)
    meta["finished_at"] = now_utc().isoformat()
    meta["errors"] = errors
    write_json(DATA / "meta.json", meta)
    log.info("done in %.1fs: %s", meta["runtime_s"], {k: meta[k] for k in ("graded_rows_added", "started_without_a_locked_prediction")})
    return 0


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    ap = argparse.ArgumentParser()
    ap.add_argument("--backtest", action="store_true")
    ap.add_argument("--no-curve", action="store_true", help="with --backtest: skip the learning curve")
    ap.add_argument("--learning-curve", action="store_true", help="re-run only the learning curve")
    ap.add_argument("--migrate-v1", action="store_true")
    ap.add_argument("--lock-check", action="store_true")
    ap.add_argument("--lock", action="store_true")
    ap.add_argument("--ablation", action="store_true", help="backtest with and without injury features, write ablation.json")
    ap.add_argument("--refresh-calib", action="store_true", help="with --backtest: recompute the calibration burn-in history")
    ap.add_argument("--since", default=backtest.CONFIG["backtest_start"])
    args = ap.parse_args()
    if args.migrate_v1:
        migrate_v1()
        return 0
    if args.lock_check:
        return run_lock_check()
    if args.lock:
        return run_lock()
    if args.learning_curve:
        run_learning_curve()
        return 0
    if args.ablation:
        run_ablation(args.since)
        return 0
    if args.backtest:
        run_backtest(args.since, not args.no_curve, args.refresh_calib)
        return 0
    return run_nightly()


if __name__ == "__main__":
    sys.exit(main())
