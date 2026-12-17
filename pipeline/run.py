"""Nightly pipeline. Usage:

    python -m pipeline.run                 # ingest, grade, predict with all three models, write public/data/*
    python -m pipeline.run --backtest      # rebuild the backfilled ledger and the learning curve (manual, not nightly)
    python -m pipeline.run --migrate-v1    # one-shot: convert schema 1 files to schema 2 (no-op when already done)

Order matters: grade stored predictions BEFORE writing new ones, and never rewrite a prediction that
already exists. Predictions are only made for games that have not tipped off. A model that is missing
from a stored prediction for a game that has not tipped off yet can be added; nothing is replaced.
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

from . import aggregates, backtest, espn, grading, ingest, ledger, predict
from . import models as M

log = logging.getLogger("pipeline.run")
ET = ZoneInfo("America/New_York")
DATA = ledger.DATA
PRED_DIR = DATA / "predictions"
PRED_SCHEMA = 2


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


def write_outputs() -> dict[str, Any]:
    """accuracy.json (per model, own rows) and versus.json (all models, common rows), from the ledger only."""
    cfg = grading.load_tolerances()
    vcfg = backtest.CONFIG
    rows = {o: ledger.load(o) for o in ledger.ORIGINS}
    stamp = now_utc().isoformat()
    note = ("Computed from the ledger files only. 'live' rows were made before tipoff by the nightly run. "
            "'backfilled' rows are a walk-forward backtest and are never mixed into the live record. "
            "Wins and losses are computed from config/tolerances.json at build time.")
    acc = {"generated_at": stamp, "note": note, "tolerances": cfg, **{o: aggregates.accuracy(rows[o], cfg) for o in ledger.ORIGINS}}
    write_json(DATA / "accuracy.json", acc)
    ver = {"generated_at": stamp, "note": note, "min_graded_for_claim": vcfg["min_graded_for_claim"],
           "models": {m: {"game_version": M.VERSIONS[m][0], "player_version": M.VERSIONS[m][1]} for m in M.MODEL_IDS},
           **{o: aggregates.versus(rows[o], vcfg["min_graded_for_claim"], vcfg["rolling_days"]) for o in ledger.ORIGINS}}
    write_json(DATA / "versus.json", ver)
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


# ---------------------------------------------------------------- backtest

def run_backtest(since: str, with_curve: bool) -> None:
    t0 = time.perf_counter()
    teams, players = ingest.load_cache()
    f = predict.build_frames(teams, players)
    refit = backtest.CONFIG["refit_days"]
    wf = backtest.walk_forward(f, since, refit)
    rows = backtest.ledger_rows(f, wf)
    ledger.replace_origin("backfilled", rows)
    walk_s = time.perf_counter() - t0
    info: dict[str, Any] = {"generated_at": now_utc().isoformat(), "window_from": since, "refit_days": refit,
                            "rows": len(rows), "walk_forward_seconds": round(walk_s, 1),
                            "fit_seconds": {n: wf[n]["fit_seconds"] for n in M.MODEL_IDS},
                            "versions": {n: list(M.VERSIONS[n]) for n in M.MODEL_IDS}}
    if with_curve:
        v = backtest.CONFIG["learning_curve"]
        lc = backtest.learning_curve(f, v["test_from"], v["test_to"], v["sizes_in_months"])
        write_json(DATA / "learning_curve.json", {"generated_at": now_utc().isoformat(), **lc})
        info["learning_curve_seconds"] = round(time.perf_counter() - t0 - walk_s, 1)
    write_json(DATA / "backtest.json", info)
    write_outputs()
    log.info("backtest done in %.0fs: %s", time.perf_counter() - t0, info)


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

    # 4. predict games that have not tipped off. New games get all models. A stored game that lacks a model
    #    (for example a schema 1 baseline-only record) gets the missing models added, never replaced.
    now_key = started.strftime("%Y-%m-%dT%H:%MZ")
    horizon = {today.isoformat(), (today + timedelta(days=1)).isoformat()}
    open_games = [g for g in games if g["state"] == "pre" and g["date"] in horizon and g["tipoff_utc"] > now_key
                  and g["season_type"] in ingest.KEEP_SEASON_TYPES]
    have = {r["game_id"]: r for r in all_records}
    need = [g for g in open_games if g["id"] not in have or set(M.MODEL_IDS) - set(have[g["id"]]["models"])]
    made = 0
    added_models = 0
    t_pred = time.perf_counter()
    if need:
        outs = {g["id"]: out_players(g["id"]) for g in need}
        fresh = predict.upcoming_records(teams, players, need, outs, now_utc().isoformat(), today.isoformat())
        by_date: dict[str, list[dict[str, Any]]] = {}
        for rec in fresh:
            if rec["game_id"] in have:
                added_models += len(predict.merge_missing_models(have[rec["game_id"]], rec))
            else:
                by_date.setdefault(rec["date"], []).append(rec)
                made += 1
        for d, new in by_date.items():
            stored.setdefault(d, []).extend(new)
        for d in sorted(set(by_date) | {have[r["game_id"]]["date"] for r in fresh if r["game_id"] in have}):
            save_prediction_file(d, stored[d])
    meta["predict_seconds"] = round(time.perf_counter() - t_pred, 1)
    meta["predictions_made"] = {"games": made, "models_added_to_stored": added_models,
                                "player_lines": sum(len(r["players"]) * 3 for r in (fresh if need else []))}

    # 5. aggregates and names, straight from the ledger files
    write_entities(teams, players, games)
    out = write_outputs()
    meta["live_rows"] = out["accuracy"]["live"]["rows"]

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
    ap.add_argument("--no-curve", action="store_true", help="with --backtest: skip the learning curve")
    ap.add_argument("--migrate-v1", action="store_true")
    ap.add_argument("--since", default=backtest.CONFIG["backtest_start"])
    args = ap.parse_args()
    if args.migrate_v1:
        migrate_v1()
        return 0
    if args.backtest:
        run_backtest(args.since, not args.no_curve)
        return 0
    return run_nightly()


if __name__ == "__main__":
    sys.exit(main())
