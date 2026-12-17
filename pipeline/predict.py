"""Baseline predictions: Elo for games, season average (with last-10 alongside) for player stat lines.

One code path builds prediction records for both the walk-forward backtest and live upcoming games,
so the backtest measures exactly what ships.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from . import elo as elo_mod
from . import ledger
from .features import MAX_PER_TEAM, STATS, build_features, eligible

GAME_MODEL = "elo_v1"
PLAYER_MODEL = "season_avg_v1"


def prepare(teams: pd.DataFrame, players: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    teams = teams.sort_values(["tipoff_utc", "game_id"]).reset_index(drop=True)
    teams["order"] = np.arange(len(teams))
    players = players.merge(teams[["game_id", "order"]], on="game_id", how="inner")
    return teams, players


def _stat_record(row: pd.Series, stat: str) -> dict[str, float]:
    base = float(row[f"{stat}_base"])
    sd = float(row[f"{stat}_std20"])
    l10 = float(row[f"{stat}_l10"]) if pd.notna(row[f"{stat}_l10"]) else base
    return {k: round(v, 2) for k, v in {
        "pred": base,
        "low": max(0.0, base - sd),
        "high": base + sd,
        "base_season": base,
        "base_l10": l10,
    }.items()}


def player_records(elig: pd.DataFrame) -> dict[str, list[dict[str, Any]]]:
    """game_id -> list of player prediction records."""
    out: dict[str, list[dict[str, Any]]] = {}
    for _, r in elig.iterrows():
        out.setdefault(r["game_id"], []).append({
            "player_id": int(r["player_id"]), "name": r["name"], "team_id": int(r["team_id"]),
            "min_l10": round(float(r["min_l10"]), 1),
            **{s: _stat_record(r, s) for s in STATS},
        })
    return out


# ------------------------------------------------------------------ backtest

def backtest_rows(teams: pd.DataFrame, players: pd.DataFrame, start_date: str) -> list[list[Any]]:
    """Walk-forward ledger rows for every final game on or after start_date. Origin is 'backfilled'."""
    teams, players = prepare(teams, players)
    game_pred, _ = elo_mod.walk_forward(teams)
    game_pred = game_pred.set_index("game_id")
    feats = build_features(players)
    elig = eligible(feats)
    elig = elig[elig["date"] >= start_date]
    recs = player_records(elig)
    actual = players.set_index(["game_id", "player_id"])

    rows: list[list[Any]] = []
    for t in teams[teams["date"] >= start_date].itertuples(index=False):
        home = {"id": int(t.home_id), "abbr": t.home_abbr}
        away = {"id": int(t.away_id), "abbr": t.away_abbr}
        gp = game_pred.loc[t.game_id]
        rows.append(ledger.game_row(t.date, t.game_id, home, away, float(gp.home_prob), float(gp.pred_margin),
                                    int(t.home_score), int(t.away_score), GAME_MODEL, "backfilled", None))
        abbr = {int(t.home_id): t.home_abbr, int(t.away_id): t.away_abbr}
        for rec in recs.get(t.game_id, []):
            a = actual.loc[(t.game_id, rec["player_id"])]
            played = (a["dnp"] == 0) and (a["min"] > 0)
            for stat in STATS:
                rows.append(ledger.player_row(t.date, t.game_id, rec["team_id"], abbr[rec["team_id"]], rec["player_id"],
                                              rec["name"], stat, rec[stat], float(a[stat]) if played else None,
                                              PLAYER_MODEL, "backfilled", None))
    return rows


# ------------------------------------------------------------------ live

def upcoming_records(teams: pd.DataFrame, players: pd.DataFrame, upcoming: list[dict[str, Any]],
                     out_ids: dict[str, set[int]], made_at: str) -> list[dict[str, Any]]:
    """Prediction records for games that have not started. Never uses anything dated on or after the game."""
    teams, players = prepare(teams, players)
    _, elo_state = elo_mod.walk_forward(teams)

    recent: dict[int, list[str]] = {}
    for tid in {g["home"]["id"] for g in upcoming} | {g["away"]["id"] for g in upcoming}:
        mine = teams[(teams["home_id"] == tid) | (teams["away_id"] == tid)].tail(3)
        recent[tid] = list(mine["game_id"])

    base_order = int(teams["order"].max()) + 1 if len(teams) else 0
    placeholders: list[dict[str, Any]] = []
    for i, g in enumerate(upcoming):
        for side, opp in (("home", "away"), ("away", "home")):
            tid, oid = g[side]["id"], g[opp]["id"]
            cand = players[(players["game_id"].isin(recent[tid])) & (players["team_id"] == tid) & (players["dnp"] == 0)]
            for pid, name in cand[["player_id", "name"]].drop_duplicates("player_id").itertuples(index=False):
                if pid in out_ids.get(g["id"], set()):
                    continue
                placeholders.append({
                    "game_id": g["id"], "date": g["date"], "season": g["season"], "player_id": pid, "name": name,
                    "team_id": tid, "opp_id": oid, "home": int(side == "home"), "starter": 0, "dnp": 1, "min": 0,
                    "pts": 0, "reb": 0, "ast": 0, "order": base_order + i,
                })
    if placeholders:
        ph = pd.DataFrame(placeholders)
        cols = [c for c in players.columns if c in ph.columns or c == "order"]
        combined = pd.concat([players[cols], ph[cols]], ignore_index=True)
        feats = build_features(combined)
        feats = feats[feats["game_id"].isin({g["id"] for g in upcoming})]
        recs = player_records(eligible(feats))
    else:
        recs = {}

    out = []
    for g in upcoming:
        p_home, margin = elo_state.predict(g["home"]["id"], g["away"]["id"], g["season"])
        out.append({
            "game_id": g["id"], "date": g["date"], "tipoff_utc": g["tipoff_utc"],
            "home": g["home"], "away": g["away"],
            "home_win_prob": round(p_home, 4), "pred_margin": round(margin, 2),
            "pick_team_id": g["home"]["id"] if p_home >= 0.5 else g["away"]["id"],
            "game_model": GAME_MODEL, "player_model": PLAYER_MODEL, "made_at": made_at,
            "players": recs.get(g["id"], []),
        })
    return out


def rows_from_records(records: list[dict[str, Any]], teams: pd.DataFrame, players: pd.DataFrame,
                      origin: str = "live") -> list[list[Any]]:
    """Grade stored prediction records against the final cache. Games not yet final are skipped."""
    final = teams.set_index("game_id")
    actual = players.set_index(["game_id", "player_id"])
    rows: list[list[Any]] = []
    for rec in records:
        gid = rec["game_id"]
        if gid not in final.index:
            continue
        t = final.loc[gid]
        rows.append(ledger.game_row(rec["date"], gid, rec["home"], rec["away"], rec["home_win_prob"], rec["pred_margin"],
                                    int(t.home_score), int(t.away_score), rec["game_model"], origin, rec["made_at"]))
        abbr = {rec["home"]["id"]: rec["home"]["abbr"], rec["away"]["id"]: rec["away"]["abbr"]}
        for p in rec["players"]:
            key = (gid, p["player_id"])
            played = key in actual.index and actual.loc[key, "dnp"] == 0 and actual.loc[key, "min"] > 0
            for stat in STATS:
                val = float(actual.loc[key, stat]) if played else None
                rows.append(ledger.player_row(rec["date"], gid, p["team_id"], abbr[p["team_id"]], p["player_id"], p["name"],
                                              stat, p[stat], val, rec["player_model"], origin, rec["made_at"]))
    return rows
