"""Probe every NBA data source and report status, latency, and sample fields.

Run locally:   python scripts/check_sources.py
Run in CI:     see .github/workflows/check-sources.yml
Writes a JSON report to --out (default: scripts/source_report.json).

Secrets: BALLDONTLIE_API_KEY (optional) is read from the environment only.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable

import requests

TIMEOUT = 20
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
# Origin used to test CORS. Cloudflare Pages will serve from *.pages.dev.
TEST_ORIGIN = "https://basketball-wizard-oracle.pages.dev"


def probe(name: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    start = time.perf_counter()
    try:
        result = fn()
        result.setdefault("ok", True)
    except Exception as exc:  # noqa: BLE001 - report every failure mode
        result = {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:200]}"}
    result["name"] = name
    result["latency_s"] = round(time.perf_counter() - start, 2)
    return result


def http_get(url: str, **kw: Any) -> requests.Response:
    headers = {"User-Agent": UA, **kw.pop("headers", {})}
    return requests.get(url, timeout=TIMEOUT, headers=headers, **kw)


def cors_header(resp: requests.Response) -> str | None:
    return resp.headers.get("Access-Control-Allow-Origin")


# ---- 1. nba_api / stats.nba.com -------------------------------------------
def check_nba_api() -> dict[str, Any]:
    from nba_api.stats.endpoints import leaguegamelog

    # Previous completed season keeps this stable regardless of today's date.
    start = time.perf_counter()
    df = leaguegamelog.LeagueGameLog(
        season="2024-25", season_type_all_star="Regular Season", timeout=TIMEOUT
    ).get_data_frames()[0]
    return {
        "rows": int(len(df)),
        "fields": list(df.columns)[:12],
        "note": f"LeagueGameLog 2024-25 in {time.perf_counter() - start:.1f}s",
    }


# ---- 2. cdn.nba.com liveData / staticData ---------------------------------
def check_cdn_scoreboard() -> dict[str, Any]:
    r = http_get(
        "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json",
        headers={"Origin": TEST_ORIGIN},
    )
    r.raise_for_status()
    sb = r.json()["scoreboard"]
    games = sb.get("games", [])
    out = {
        "status": r.status_code,
        "game_date": sb.get("gameDate"),
        "games_today": len(games),
        "cors_allow_origin": cors_header(r),
        "cache_control": r.headers.get("Cache-Control"),
        "fields": list(games[0].keys())[:14] if games else [],
    }
    out["_first_game_id"] = games[0]["gameId"] if games else None
    return out


def check_cdn_schedule() -> dict[str, Any]:
    r = http_get("https://cdn.nba.com/static/json/staticData/scheduleLeagueV2.json")
    r.raise_for_status()
    sched = r.json()["leagueSchedule"]
    dates = sched["gameDates"]
    n_games = sum(len(d["games"]) for d in dates)
    first_game = dates[0]["games"][0]
    return {
        "status": r.status_code,
        "season": sched.get("seasonYear"),
        "game_dates": len(dates),
        "games": n_games,
        "bytes": len(r.content),
        "fields": list(first_game.keys())[:14],
    }


def check_cdn_boxscore(game_id: str | None) -> dict[str, Any]:
    if not game_id:
        return {"ok": None, "note": "no game id from today's scoreboard to test"}
    r = http_get(
        f"https://cdn.nba.com/static/json/liveData/boxscore/boxscore_{game_id}.json",
        headers={"Origin": TEST_ORIGIN},
    )
    return {
        "status": r.status_code,
        "ok": r.status_code == 200,
        "cors_allow_origin": cors_header(r),
        "note": "403/404 is normal before tipoff",
    }


def check_cdn_pbp(game_id: str | None) -> dict[str, Any]:
    if not game_id:
        return {"ok": None, "note": "no game id from today's scoreboard to test"}
    r = http_get(
        f"https://cdn.nba.com/static/json/liveData/playbyplay/playbyplay_{game_id}.json",
        headers={"Origin": TEST_ORIGIN},
    )
    return {
        "status": r.status_code,
        "ok": r.status_code == 200,
        "cors_allow_origin": cors_header(r),
        "note": "403/404 is normal before tipoff",
    }


# ---- 3. ESPN site API ------------------------------------------------------
def check_espn_scoreboard() -> dict[str, Any]:
    d = (date.today() - timedelta(days=1)).strftime("%Y%m%d")
    r = http_get(
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
        params={"dates": d},
        headers={"Origin": TEST_ORIGIN},
    )
    r.raise_for_status()
    j = r.json()
    events = j.get("events", [])
    return {
        "status": r.status_code,
        "date_queried": d,
        "events": len(events),
        "cors_allow_origin": cors_header(r),
        "fields": list(events[0].keys())[:12] if events else list(j.keys()),
        "_first_event_id": events[0]["id"] if events else None,
    }


def check_espn_summary(event_id: str | None) -> dict[str, Any]:
    if not event_id:
        return {"ok": None, "note": "no completed ESPN event yesterday to test"}
    r = http_get(
        "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary",
        params={"event": event_id},
        headers={"Origin": TEST_ORIGIN},
    )
    r.raise_for_status()
    j = r.json()
    players = j.get("boxscore", {}).get("players", [])
    return {
        "status": r.status_code,
        "cors_allow_origin": cors_header(r),
        "has_boxscore_players": bool(players),
        "has_plays": bool(j.get("plays")),
        "fields": list(j.keys())[:12],
    }


# ---- 4. balldontlie --------------------------------------------------------
def check_balldontlie() -> dict[str, Any]:
    key = os.environ.get("BALLDONTLIE_API_KEY")
    headers = {"Authorization": key} if key else {}
    r = http_get("https://api.balldontlie.io/v1/teams", headers=headers)
    if r.status_code == 401 and not key:
        return {
            "ok": False,
            "status": 401,
            "note": "API key required even on free tier. Set BALLDONTLIE_API_KEY.",
        }
    r.raise_for_status()
    j = r.json()
    return {
        "status": r.status_code,
        "teams": len(j.get("data", [])),
        "authenticated": bool(key),
        "fields": list(j["data"][0].keys()) if j.get("data") else [],
    }


# ---- 5. Headshots ----------------------------------------------------------
def check_headshot() -> dict[str, Any]:
    person_id = 2544  # LeBron James
    r = http_get(
        f"https://cdn.nba.com/headshots/nba/latest/1040x760/{person_id}.png",
        headers={"Origin": TEST_ORIGIN},
    )
    return {
        "status": r.status_code,
        "ok": r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image"),
        "bytes": len(r.content),
        "content_type": r.headers.get("Content-Type"),
        "cors_allow_origin": cors_header(r),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="scripts/source_report.json")
    ap.add_argument("--label", default="local")
    args = ap.parse_args()

    results: list[dict[str, Any]] = []
    results.append(probe("nba_api stats.nba.com LeagueGameLog", check_nba_api))
    sb = probe("cdn.nba.com todaysScoreboard", check_cdn_scoreboard)
    results.append(sb)
    results.append(probe("cdn.nba.com scheduleLeagueV2", check_cdn_schedule))
    gid = sb.get("_first_game_id")
    results.append(probe("cdn.nba.com boxscore", lambda: check_cdn_boxscore(gid)))
    results.append(probe("cdn.nba.com playbyplay", lambda: check_cdn_pbp(gid)))
    esb = probe("ESPN scoreboard", check_espn_scoreboard)
    results.append(esb)
    eid = esb.get("_first_event_id")
    results.append(probe("ESPN summary", lambda: check_espn_summary(eid)))
    results.append(probe("balldontlie teams", check_balldontlie))
    results.append(probe("cdn.nba.com headshot", check_headshot))

    for r in results:
        r.pop("_first_game_id", None)
        r.pop("_first_event_id", None)

    report = {
        "label": args.label,
        "checked_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "results": results,
    }
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print(f"Source check [{args.label}] {report['checked_at']}")
    for r in results:
        flag = {True: "OK  ", False: "FAIL", None: "SKIP"}[r.get("ok")]
        extra = r.get("error") or r.get("note") or ""
        print(f"  {flag} {r['name']:<40} {r['latency_s']:>6.2f}s  status={r.get('status', '-')} {extra}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
