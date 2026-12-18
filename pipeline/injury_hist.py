"""Historical injury statuses, built once from the official NBA injury report as compiled by SportsDataverse.

Source: https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nba_stats_injury_report
(CC BY 4.0 on the compilation; the underlying reports are the NBA's. See DATA_SOURCES.md.)

The raw release is every 15 minute version of every report, with free text reasons. None of that is stored.
What is kept, per (game, team), is the last report version published at or before the nominal lock
(tipoff minus LOCK_MINUTES), reduced to player id, status and the report time:

    pipeline/cache/injury_hist.csv.gz        game_id, player_id, team_id, status, asof
    pipeline/cache/injury_hist_games.csv.gz  game_id, team_id, asof, n_listed   (a report existed before the lock)

The second file is what tells "nobody was listed" apart from "no report had been filed yet".
Run locally, not in CI:  python -m pipeline.injury_hist --build inj_2026.csv inj_2027.csv
"""

from __future__ import annotations

import re
import sys
import unicodedata
from pathlib import Path

import pandas as pd

from . import injuries

CACHE = Path(__file__).parent / "cache"
HIST_FILE = CACHE / "injury_hist.csv.gz"
HIST_GAMES_FILE = CACHE / "injury_hist_games.csv.gz"
HIST_COLS = ["game_id", "player_id", "team_id", "status", "asof"]
GAMES_COLS = ["game_id", "team_id", "asof", "n_listed"]
SOURCE = "nba_report"

# NBA abbreviation -> ESPN abbreviation, for the ones that differ.
ABBR = {"GSW": "GS", "NYK": "NY", "SAS": "SA", "NOP": "NO", "UTA": "UTAH", "WAS": "WSH"}
SUFFIX = {"jr", "sr", "ii", "iii", "iv", "v"}
# Reports stamped before this Eastern hour are placeholders (midnight rows, "not yet submitted" shells).
MIN_REPORT_HOUR = 8


def norm_name(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name)).encode("ascii", "ignore").decode().lower()
    toks = [t for t in re.sub(r"[^a-z\s]", " ", s).split() if t not in SUFFIX]
    return " ".join(toks)


def flip_name(report_name: str) -> str:
    """'Trent Jr., Gary' -> 'gary trent'. Names without a comma are used as they are."""
    if "," in report_name:
        last, first = report_name.split(",", 1)
        return norm_name(f"{first.strip()} {last.strip()}")
    return norm_name(report_name)


def _roster_maps(player_games: pd.DataFrame) -> tuple[dict, dict]:
    pg = player_games[["player_id", "team_id", "name"]].drop_duplicates().copy()
    pg["n"] = pg["name"].map(norm_name)
    by_team = {(r.n, int(r.team_id)): int(r.player_id) for r in pg.itertuples(index=False)}
    glob = pg.drop_duplicates(["n", "player_id"]).groupby("n")["player_id"].agg(list)
    unique = {n: int(v[0]) for n, v in glob.items() if len(v) == 1}
    return by_team, unique


def _abbr_by_nba_team(raw: pd.DataFrame) -> dict[int, str]:
    """A team's abbreviation is the one that appears in all of its matchups. Rows carry only the full team name."""
    cand: dict[int, list[set[str]]] = {}
    for r in raw[["team_id", "home_team_abbr", "away_team_abbr"]].drop_duplicates().itertuples(index=False):
        cand.setdefault(int(r.team_id), []).append({r.home_team_abbr, r.away_team_abbr})
    out = {}
    for tid, sets in cand.items():
        common = set.intersection(*sets)
        if len(common) == 1:
            a = next(iter(common))
            out[tid] = ABBR.get(a, a)
    return out


def build(raw: pd.DataFrame, team_games: pd.DataFrame, player_games: pd.DataFrame,
          minutes: int = injuries.LOCK_MINUTES) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    """Reduce raw report rows to the point-in-time tables. Returns (rows, games, diagnostics)."""
    d = raw[["report_datetime", "game_date", "away_team_abbr", "home_team_abbr", "team", "report_player_name",
             "current_status", "reason", "team_id"]].copy()
    d["t_et"] = pd.to_datetime(d["report_datetime"])
    d = d[d["t_et"].dt.hour >= MIN_REPORT_HOUR]
    d["asof"] = (d["t_et"].dt.tz_localize("America/New_York", ambiguous="NaT", nonexistent="shift_forward")
                 .dt.tz_convert("UTC").dt.strftime("%Y-%m-%dT%H:%M:%SZ"))
    d = d[d["asof"].notna()]
    # A shell row means the team had not filed yet. It is not a report.
    d = d[d["reason"].fillna("") != "NOT YET SUBMITTED"]
    for c in ("away_team_abbr", "home_team_abbr"):
        d[c] = d[c].replace(ABBR)

    g = team_games[["game_id", "date", "tipoff_utc", "home_id", "away_id", "home_abbr", "away_abbr"]].copy()
    g["lock"] = [injuries.nominal_lock(t, minutes) for t in g["tipoff_utc"]]
    d = d.merge(g.rename(columns={"home_abbr": "home_team_abbr", "away_abbr": "away_team_abbr"}),
                left_on=["game_date", "home_team_abbr", "away_team_abbr"],
                right_on=["date", "home_team_abbr", "away_team_abbr"], how="inner")
    diag = {"games_in_cache": int(len(g)), "games_matched_to_a_report": int(d["game_id"].nunique())}
    d["tipoff_iso"] = [injuries.iso(t) for t in d["tipoff_utc"]]
    diag["reports_after_tipoff_share"] = round(float((d["asof"] > d["tipoff_iso"]).mean()), 4)

    d = d[d["asof"] <= d["lock"]]  # nothing published after the lock is ever read
    # NBA team id -> ESPN team id, through the abbreviation shared by every matchup the team appears in
    abbr_to_id = {**dict(zip(g["home_abbr"], g["home_id"])), **dict(zip(g["away_abbr"], g["away_id"]))}
    d["team_abbr"] = d["team_id"].map(_abbr_by_nba_team(raw))
    d["espn_team"] = d["team_abbr"].map(abbr_to_id)
    d = d[d["espn_team"].notna()]
    d["espn_team"] = d["espn_team"].astype(int)
    d = d[(d["espn_team"] == d["home_id"]) | (d["espn_team"] == d["away_id"])]

    # last report version per (game, team) at or before the lock
    last = d.groupby(["game_id", "espn_team"])["asof"].transform("max")
    d = d[d["asof"] == last]
    games = (d.groupby(["game_id", "espn_team"]).agg(asof=("asof", "first"), n_listed=("report_player_name", "count"))
             .reset_index().rename(columns={"espn_team": "team_id"}))[GAMES_COLS]

    p = d[d["report_player_name"].notna()].copy()
    p["status"] = p["current_status"].map(injuries.norm_status)
    p = p[p["status"].notna() & (p["status"] != "available")]
    by_team, unique = _roster_maps(player_games)
    p["n"] = p["report_player_name"].map(flip_name)
    p["player_id"] = [by_team.get((n, t), unique.get(n)) for n, t in zip(p["n"], p["espn_team"])]
    diag["listed_rows"] = int(len(p))
    diag["listed_rows_matched_to_espn_player"] = int(p["player_id"].notna().sum())
    p = p[p["player_id"].notna()]
    rows = (p.drop(columns=["team_id"]).rename(columns={"espn_team": "team_id"})[["game_id", "player_id", "team_id", "status", "asof"]]
            .astype({"player_id": int, "team_id": int}).drop_duplicates(["game_id", "player_id"], keep="last")
            .sort_values(["game_id", "team_id", "player_id"]).reset_index(drop=True))

    both = int(len(g) * 2)
    diag["game_teams_with_a_report_before_lock"] = int(len(games))
    diag["game_teams_total"] = both
    diag["coverage"] = round(len(games) / both, 4)
    return rows[HIST_COLS], games, diag


def load_hist(path: Path = HIST_FILE) -> pd.DataFrame:
    return pd.read_csv(path) if path.exists() else pd.DataFrame(columns=HIST_COLS)


def load_hist_games(path: Path = HIST_GAMES_FILE) -> pd.DataFrame:
    return pd.read_csv(path) if path.exists() else pd.DataFrame(columns=GAMES_COLS)


def hist_game_states(hist: pd.DataFrame) -> pd.DataFrame:
    """Same shape as injuries.game_states, so the two sources plug into the same feature code."""
    out = hist.copy()
    out["game_id"] = out["game_id"].astype(str)
    out["status"] = out["status"].map(injuries.two_level)   # official five levels -> ESPN's two
    out = out[out["status"].notna()].copy()
    out["code"] = out["status"].map(injuries.code)
    return out[["game_id", "player_id", "team_id", "status", "code", "asof"]].reset_index(drop=True)


def combined_states(games: pd.DataFrame, log_df: pd.DataFrame, snaps: pd.DataFrame,
                    hist: pd.DataFrame | None = None, hist_games: pd.DataFrame | None = None) -> pd.DataFrame:
    """Per-game injury state at the nominal lock for every game in `games` (game_id, tipoff_utc, home_id, away_id).

    A (game, team) with an official report before its lock takes the report. Otherwise it takes the ESPN log at the
    lock, if the log was running then. The two sources are never blended inside one (game, team)."""
    hist = load_hist() if hist is None else hist
    hist_games = load_hist_games() if hist_games is None else hist_games
    h = hist_game_states(hist)
    have = set(zip(hist_games["game_id"].astype(str), hist_games["team_id"].astype(int)))
    e = injuries.game_states(log_df, snaps, games)
    if len(e):
        e = e[[(g, int(t)) not in have for g, t in zip(e["game_id"].astype(str), e["team_id"])]]
    ids = set(games["game_id"].astype(str))
    h = h[h["game_id"].isin(ids)]
    out = pd.concat([h, e.assign(game_id=e["game_id"].astype(str))], ignore_index=True)
    return out


if __name__ == "__main__":
    if len(sys.argv) < 3 or sys.argv[1] != "--build":
        raise SystemExit("usage: python -m pipeline.injury_hist --build <release csv> [<release csv> ...]")
    raw = pd.concat([pd.read_csv(p) for p in sys.argv[2:]], ignore_index=True)
    tg = pd.read_csv(CACHE / "team_games.csv.gz", dtype={"game_id": str})
    pg = pd.read_csv(CACHE / "player_games.csv.gz", dtype={"game_id": str})
    rows, games, diag = build(raw, tg, pg)
    rows.to_csv(HIST_FILE, index=False)
    games.to_csv(HIST_GAMES_FILE, index=False)
    for k, v in diag.items():
        print(f"{k}: {v}")
    print(f"rows {len(rows)}  {HIST_FILE.stat().st_size} bytes   games {len(games)}  {HIST_GAMES_FILE.stat().st_size} bytes")
