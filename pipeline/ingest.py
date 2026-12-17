"""Pull final games from ESPN into a committed cache (team games and player box scores).

Cache lives in pipeline/cache/*.csv.gz so nightly runs only fetch new dates.
Games that fail to fetch are skipped and listed in cache/missing.json. Nothing is invented.
"""

from __future__ import annotations

import json
import logging
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pandas as pd

from . import espn

log = logging.getLogger("pipeline.ingest")

CACHE = Path(__file__).parent / "cache"
TEAM_FILE = CACHE / "team_games.csv.gz"
PLAYER_FILE = CACHE / "player_games.csv.gz"
MISSING_FILE = CACHE / "missing.json"

# ESPN season types: 2 regular season, 3 postseason, 5 play-in. 1 is preseason (ignored).
KEEP_SEASON_TYPES = {2, 3, 5}

TEAM_COLS = ["game_id", "date", "season", "season_type", "tipoff_utc", "home_id", "away_id",
             "home_abbr", "away_abbr", "home_score", "away_score"]
PLAYER_COLS = ["game_id", "date", "season", "player_id", "name", "team_id", "opp_id", "home",
               "starter", "dnp", "min", "pts", "reb", "ast", "stl", "blk", "tov", "fgm", "fga",
               "tpm", "tpa", "ftm", "fta", "pm"]


def _int(x: Any) -> int:
    try:
        return int(str(x).strip())
    except (ValueError, TypeError):
        return 0


def _made_att(x: str) -> tuple[int, int]:
    try:
        a, b = str(x).split("-")
        return int(a), int(b)
    except ValueError:
        return 0, 0


def load_cache() -> tuple[pd.DataFrame, pd.DataFrame]:
    teams = pd.read_csv(TEAM_FILE, dtype={"game_id": str}) if TEAM_FILE.exists() else pd.DataFrame(columns=TEAM_COLS)
    players = pd.read_csv(PLAYER_FILE, dtype={"game_id": str}) if PLAYER_FILE.exists() else pd.DataFrame(columns=PLAYER_COLS)
    return teams, players


def save_cache(teams: pd.DataFrame, players: pd.DataFrame) -> None:
    CACHE.mkdir(parents=True, exist_ok=True)
    teams.sort_values(["date", "tipoff_utc", "game_id"]).to_csv(TEAM_FILE, index=False)
    players.sort_values(["date", "game_id", "team_id", "player_id"]).to_csv(PLAYER_FILE, index=False)


def parse_event(event: dict[str, Any], date_et: str, summ: dict[str, Any]) -> tuple[dict, list[dict]] | None:
    comp = event["competitions"][0]
    by_side = {c["homeAway"]: c for c in comp["competitors"]}
    if "home" not in by_side or "away" not in by_side:
        return None
    home, away = by_side["home"], by_side["away"]
    season = event.get("season", {})
    season_year = _int(season.get("year"))
    team_row = {
        "game_id": event["id"], "date": date_et, "season": season_year,
        "season_type": _int(season.get("type")), "tipoff_utc": event["date"],
        "home_id": _int(home["team"]["id"]), "away_id": _int(away["team"]["id"]),
        "home_abbr": home["team"].get("abbreviation"), "away_abbr": away["team"].get("abbreviation"),
        "home_score": _int(home.get("score")), "away_score": _int(away.get("score")),
    }
    side_of = {_int(home["team"]["id"]): True, _int(away["team"]["id"]): False}
    rows: list[dict] = []
    for team_block in summ.get("boxscore", {}).get("players", []):
        tid = _int(team_block["team"]["id"])
        if tid not in side_of:
            continue
        opp = team_row["away_id"] if side_of[tid] else team_row["home_id"]
        for grp in team_block.get("statistics", []):
            labels = grp.get("labels", [])
            for a in grp.get("athletes", []):
                ath = a["athlete"]
                stats = dict(zip(labels, a.get("stats", [])))
                dnp = bool(a.get("didNotPlay")) or not stats
                fgm, fga = _made_att(stats.get("FG", "0-0"))
                tpm, tpa = _made_att(stats.get("3PT", "0-0"))
                ftm, fta = _made_att(stats.get("FT", "0-0"))
                rows.append({
                    "game_id": event["id"], "date": date_et, "season": season_year,
                    "player_id": _int(ath["id"]), "name": ath.get("displayName"),
                    "team_id": tid, "opp_id": opp, "home": int(side_of[tid]),
                    "starter": int(bool(a.get("starter"))), "dnp": int(dnp),
                    "min": 0 if dnp else _int(stats.get("MIN")),
                    "pts": 0 if dnp else _int(stats.get("PTS")),
                    "reb": 0 if dnp else _int(stats.get("REB")),
                    "ast": 0 if dnp else _int(stats.get("AST")),
                    "stl": 0 if dnp else _int(stats.get("STL")),
                    "blk": 0 if dnp else _int(stats.get("BLK")),
                    "tov": 0 if dnp else _int(stats.get("TO")),
                    "fgm": fgm, "fga": fga, "tpm": tpm, "tpa": tpa, "ftm": ftm, "fta": fta,
                    "pm": 0 if dnp else _int(str(stats.get("+/-", "0")).replace("+", "")),
                })
    return team_row, rows


def _fetch_game(args: tuple[dict, str]) -> tuple[str, tuple[dict, list[dict]] | None]:
    event, date_et = args
    summ = espn.summary(event["id"])
    if not summ:
        return event["id"], None
    parsed = parse_event(event, date_et, summ)
    if parsed is None or not parsed[1]:
        return event["id"], None
    return event["id"], parsed


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def ingest(start: date, end: date, workers: int = 4) -> dict[str, int]:
    teams, players = load_cache()
    known = set(teams["game_id"].astype(str))
    missing: dict[str, str] = json.loads(MISSING_FILE.read_text()) if MISSING_FILE.exists() else {}
    new_team: list[dict] = []
    new_players: list[dict] = []
    stats = {"dates": 0, "final_games_seen": 0, "new_games": 0, "failed_games": 0, "skipped_non_regular": 0}

    for d in daterange(start, end):
        sb = espn.scoreboard(d.strftime("%Y%m%d"))
        stats["dates"] += 1
        if sb is None:
            missing[f"scoreboard:{d.isoformat()}"] = "fetch failed"
            continue
        todo: list[tuple[dict, str]] = []
        for ev in sb.get("events", []):
            st = ev.get("status", {}).get("type", {})
            if not st.get("completed"):
                continue
            if _int(ev.get("season", {}).get("type")) not in KEEP_SEASON_TYPES:
                stats["skipped_non_regular"] += 1
                continue
            stats["final_games_seen"] += 1
            if ev["id"] in known:
                continue
            todo.append((ev, d.isoformat()))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for gid, parsed in pool.map(_fetch_game, todo):
                if parsed is None:
                    stats["failed_games"] += 1
                    missing[f"game:{gid}"] = f"summary failed on {d.isoformat()}"
                    continue
                missing.pop(f"game:{gid}", None)
                new_team.append(parsed[0])
                new_players.extend(parsed[1])
                known.add(gid)
                stats["new_games"] += 1
        if stats["dates"] % 20 == 0:
            log.info("ingest progress: %s (%d new games)", d, stats["new_games"])

    if new_team:
        teams = pd.concat([teams, pd.DataFrame(new_team, columns=TEAM_COLS)], ignore_index=True)
        players = pd.concat([players, pd.DataFrame(new_players, columns=PLAYER_COLS)], ignore_index=True)
        teams = teams.drop_duplicates("game_id", keep="last")
        players = players.drop_duplicates(["game_id", "player_id"], keep="last")
        save_cache(teams, players)
    CACHE.mkdir(parents=True, exist_ok=True)
    MISSING_FILE.write_text(json.dumps(missing, indent=1, sort_keys=True))
    stats["player_rows_added"] = len(new_players)
    return stats
