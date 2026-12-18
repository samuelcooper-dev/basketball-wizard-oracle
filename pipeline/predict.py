"""Frames, live predictions and grading for all three contenders.

One code path builds the feature frames for the walk-forward backtest and for upcoming games, so the
backtest measures exactly what ships. Every model reads the same rows and the same training cutoff.

Prediction store (public/data/predictions/{date}.json, schema 2), one record per game:
  models  {model: {game_version, player_version, made_at, trained_through, n_train_games, n_train_players}}
  game    {model: {home_win_prob, pred_margin}}
  players [{player_id, name, team_id, min_l10, inj, p: {model: {pts: [pred, low, high], reb: [...], ast: [...]}}}]
  lock_at the real time the lock run froze the record (null for records made before Phase 1.6)
  inj_out_share {home, away}: the injury input the models saw. players[].inj is the player's own status or null.
Stored predictions are never rewritten. A model that is missing from a game that has not tipped off yet
can be added later. Nothing is ever replaced.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd

from . import calibration, design, ledger
from . import elo as elo_mod
from . import models as M
from .features import STATS

log = logging.getLogger("pipeline.predict")
WARMUP_MIN_GAMES = 8   # a game trains the models only when both teams have played at least this many


@dataclass
class Frames:
    teams: pd.DataFrame    # final games (+ placeholders for upcoming), ordered
    players: pd.DataFrame
    gd: pd.DataFrame       # one row per game: GAME_FEATURES + targets
    el: pd.DataFrame       # one row per eligible player-game: PLAYER_FEATURES + stats
    elo: elo_mod.Elo       # state after the last final game


def prepare(teams: pd.DataFrame, players: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    teams = teams.sort_values(["tipoff_utc", "game_id"]).reset_index(drop=True)
    teams["order"] = np.arange(len(teams))
    players = players.merge(teams[["game_id", "order"]], on="game_id", how="inner")
    return teams, players


def build_frames(teams: pd.DataFrame, players: pd.DataFrame, upcoming: list[dict[str, Any]] | None = None,
                 out_ids: dict[str, set[int]] | None = None, inj: pd.DataFrame | None = None) -> Frames:
    """Feature frames for every final game, plus placeholder rows for upcoming games if given.

    inj is the point-in-time injury state per game (game_id, player_id, team_id, status, code, asof), already cut at
    each game's lock. Without it every injury feature is 0."""
    teams, players = prepare(teams, players)
    elo_df, state = elo_mod.walk_forward(teams)
    elo_diff = elo_df.set_index("game_id")["elo_diff"]

    if upcoming:
        base = int(teams["order"].max()) + 1 if len(teams) else 0
        ph_t, ph_p = [], []
        recent: dict[int, list[str]] = {}
        for tid in {g["home"]["id"] for g in upcoming} | {g["away"]["id"] for g in upcoming}:
            mine = teams[(teams["home_id"] == tid) | (teams["away_id"] == tid)].tail(3)
            recent[tid] = list(mine["game_id"])
        diffs = {}
        for i, g in enumerate(upcoming):
            ph_t.append({"game_id": g["id"], "date": g["date"], "season": g["season"], "season_type": g["season_type"],
                         "tipoff_utc": g["tipoff_utc"], "home_id": g["home"]["id"], "away_id": g["away"]["id"],
                         "home_abbr": g["home"]["abbr"], "away_abbr": g["away"]["abbr"],
                         "home_score": np.nan, "away_score": np.nan, "order": base + i})
            diffs[g["id"]] = state.diff(g["home"]["id"], g["away"]["id"], g["season"])
            for side, opp in (("home", "away"), ("away", "home")):
                tid, oid = g[side]["id"], g[opp]["id"]
                cand = players[(players["game_id"].isin(recent[tid])) & (players["team_id"] == tid) & (players["dnp"] == 0)]
                for pid, name in cand[["player_id", "name"]].drop_duplicates("player_id").itertuples(index=False):
                    if pid in (out_ids or {}).get(g["id"], set()):
                        continue
                    ph_p.append({"game_id": g["id"], "date": g["date"], "season": g["season"], "player_id": pid, "name": name,
                                 "team_id": tid, "opp_id": oid, "home": int(side == "home"), "starter": 0, "dnp": 1, "min": 0,
                                 "pts": 0, "reb": 0, "ast": 0, "order": base + i})
        teams = pd.concat([teams, pd.DataFrame(ph_t)], ignore_index=True)
        if ph_p:
            ph = pd.DataFrame(ph_p)
            cols = [c for c in players.columns if c in ph.columns]
            players = pd.concat([players[cols], ph[cols]], ignore_index=True)
        elo_diff = pd.concat([elo_diff, pd.Series(diffs)])

    long = design.team_long(teams, players)
    share = design.team_out_share(players, long, inj)
    gd = design.game_design(teams, long, elo_diff, share)
    el = design.player_sets(design.player_design(players, long, inj, share))
    return Frames(teams, players, gd, el, state)


def training_sets(f: Frames, before: str, since: str | None = None) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Rows strictly before `before` that have a known outcome. Same rows for every model."""
    g = f.gd[(f.gd["date"] < before) & f.gd["home_win"].notna() & (f.gd["n_min"] >= WARMUP_MIN_GAMES)]
    p = f.el[(f.el["date"] < before) & f.el["min"].notna()]
    if since:
        g, p = g[g["date"] >= since], p[p["date"] >= since]
    return g, p


def fit_all(f: Frames, before: str, since: str | None = None, names: list[str] | None = None,
            injury: bool = True) -> dict[str, Any]:
    g, p = training_sets(f, before, since)
    return {n: M.make(n, injury=injury).fit(g, p) for n in (names or M.MODEL_IDS)}


# ------------------------------------------------------------------ live

def upcoming_records(teams: pd.DataFrame, players: pd.DataFrame, upcoming: list[dict[str, Any]],
                     out_ids: dict[str, set[int]], made_at: str, today: str, inj: pd.DataFrame | None = None,
                     lock_at: str | None = None, calibrators: dict[str, calibration.Platt] | None = None) -> list[dict[str, Any]]:
    """Prediction records, all three models, for games that have not started.

    Models are trained on every final game before today, so no model has seen the game date or later.
    inj holds the injury state for every game the models train on and for the upcoming ones, cut at each lock."""
    f = build_frames(teams, players, upcoming, out_ids, inj)
    g_tr, p_tr = training_sets(f, today)
    fitted = {n: M.make(n).fit(g_tr, p_tr) for n in M.MODEL_IDS}
    trained_through = str(g_tr["date"].max()) if len(g_tr) else None
    ids = {g["id"] for g in upcoming}
    gq = f.gd[f.gd["game_id"].isin(ids)]
    pq = f.el[f.el["game_id"].isin(ids)]
    gpred = {n: m.predict_games(gq).set_index(gq["game_id"]) for n, m in fitted.items()}
    cal = {n: c for n, c in (calibrators or {}).items() if c.active}
    raw_prob = {n: gpred[n]["home_prob"].copy() for n in gpred}
    for n, c in cal.items():
        gpred[n]["home_prob"] = c.apply(gpred[n]["home_prob"].to_numpy())
    ppred = {n: m.predict_players(pq) for n, m in fitted.items()}
    meta = {n: {"game_version": M.VERSIONS[n][0] + (calibration.SUFFIX if n in cal else ""), "player_version": M.VERSIONS[n][1], "made_at": made_at,
                "trained_through": trained_through, "n_train_games": int(len(g_tr)), "n_train_players": int(len(p_tr)),
                **({"calibration": {"method": "platt", "a": round(cal[n].a, 4), "b": round(cal[n].b, 4), "n_fit": cal[n].n}} if n in cal else {})}
            for n in M.MODEL_IDS}

    share = f.gd.set_index("game_id")[["out_share_home", "out_share_away"]]
    by_game: dict[str, list[int]] = {}
    for pos, gid in enumerate(pq["game_id"].to_numpy()):
        by_game.setdefault(gid, []).append(pos)
    pq = pq.reset_index(drop=True)
    pp = {n: {s: d.reset_index(drop=True) for s, d in r.items()} for n, r in ppred.items()}

    out = []
    for g in upcoming:
        gid = g["id"]
        game = {n: {"home_win_prob": round(float(gpred[n].loc[gid, "home_prob"]), 4),
                    "pred_margin": round(float(gpred[n].loc[gid, "margin"]), 2),
                    **({"home_win_prob_raw": round(float(raw_prob[n].loc[gid]), 4)} if n in cal else {})} for n in M.MODEL_IDS}
        plist = []
        for pos in by_game.get(gid, []):
            r = pq.iloc[pos]
            plist.append({"player_id": int(r["player_id"]), "name": r["name"], "team_id": int(r["team_id"]),
                          "min_l10": round(float(r["min_l10"]), 1),
                          "inj": r["inj_status"] if isinstance(r["inj_status"], str) else None,
                          "p": {n: {s: [round(float(pp[n][s].at[pos, c]), 2) for c in ("pred", "low", "high")] for s in STATS}
                                for n in M.MODEL_IDS}})
        out.append({"game_id": gid, "date": g["date"], "tipoff_utc": g["tipoff_utc"], "home": g["home"], "away": g["away"],
                    "models": meta, "game": game, "players": plist, "lock_at": lock_at,
                    "inj_out_share": {"home": round(float(share.at[gid, "out_share_home"]), 3),
                                      "away": round(float(share.at[gid, "out_share_away"]), 3)}})
    return out


def merge_missing_models(stored: dict[str, Any], fresh: dict[str, Any]) -> list[str]:
    """Add models present in `fresh` but absent from `stored`. Existing entries are never touched."""
    added = [n for n in fresh["models"] if n not in stored["models"]]
    fresh_players = {p["player_id"]: p for p in fresh["players"]}
    for n in added:
        stored["models"][n] = fresh["models"][n]
        stored["game"][n] = fresh["game"][n]
        for p in stored["players"]:
            fp = fresh_players.get(p["player_id"])
            if fp and n in fp["p"]:
                p["p"][n] = fp["p"][n]
    return added


def migrate_record_v1(rec: dict[str, Any]) -> dict[str, Any]:
    """Schema 1 stored a single baseline prediction per game. Wrap it as a baseline-only schema 2 record."""
    meta = {"game_version": rec["game_model"], "player_version": rec["player_model"], "made_at": rec["made_at"],
            "trained_through": None, "n_train_games": 0, "n_train_players": 0}
    return {
        "game_id": rec["game_id"], "date": rec["date"], "tipoff_utc": rec["tipoff_utc"], "home": rec["home"], "away": rec["away"],
        "models": {M.BASELINE: meta},
        "game": {M.BASELINE: {"home_win_prob": rec["home_win_prob"], "pred_margin": rec["pred_margin"]}},
        "players": [{"player_id": p["player_id"], "name": p["name"], "team_id": p["team_id"], "min_l10": p["min_l10"],
                     "p": {M.BASELINE: {s: [p[s]["pred"], p[s]["low"], p[s]["high"]] for s in STATS}}} for p in rec["players"]],
    }


# ------------------------------------------------------------------ grading into ledger rows

def rows_from_records(records: list[dict[str, Any]], teams: pd.DataFrame, players: pd.DataFrame,
                      origin: str = "live", skip_games: set[str] | None = None) -> list[list[Any]]:
    """Raw ledger rows for stored predictions whose games are now final. Games not yet final are skipped.

    A player with 0 minutes, or no box score line, becomes a "dnp" row with a null actual. A player who played
    limited minutes is "played" and keeps his stat line."""
    final = teams.set_index("game_id")
    actual = players.set_index(["game_id", "player_id"])
    rows: list[list[Any]] = []
    for rec in records:
        gid = rec["game_id"]
        if gid not in final.index or (skip_games and gid in skip_games):
            continue
        t = final.loc[gid]
        hid, aid = rec["home"]["id"], rec["away"]["id"]
        lock_at = rec.get("lock_at")
        share = rec.get("inj_out_share") or {}
        for n, meta in rec["models"].items():
            gp = rec["game"][n]
            rows.append(ledger.game_row(rec["date"], gid, hid, aid, n, meta["game_version"], gp["home_win_prob"], gp["pred_margin"],
                                        int(t.home_score), int(t.away_score), origin, meta["made_at"], lock_at))
        for p in rec["players"]:
            key = (gid, p["player_id"])
            in_box = key in actual.index and actual.loc[key, "dnp"] == 0
            minutes = float(actual.loc[key, "min"]) if in_box else None
            opp = aid if p["team_id"] == hid else hid
            side_share = share.get("home" if p["team_id"] == hid else "away")
            for n, byst in p["p"].items():
                meta = rec["models"][n]
                for s in STATS:
                    pred, low, high = byst[s]
                    act = float(actual.loc[key, s]) if in_box and minutes and minutes > 0 else None
                    rows.append(ledger.player_row(rec["date"], gid, p["team_id"], opp, p["player_id"], s, n, meta["player_version"],
                                                  pred, low, high, act, origin, meta["made_at"],
                                                  status=ledger.player_status(minutes, act), lock_at=lock_at,
                                                  inj_status=p.get("inj"), inj_out_share=side_share))
    return rows
