"""Feature tables shared by all three contenders. One table for games, one for player lines.

Leakage rule, same as features.py: a value at row i is computed only from rows strictly before i in
game order. Rolling windows are taken over games the player actually played, then carried forward
over missed games with ffill().shift(1), so a row never sees its own game or anything later.

Placeholder rows (upcoming games: NaN scores, NaN stats) go through the same code, which is how live
predictions and the backtest share one path.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from .features import STATS, build_features, eligible

M0 = 120.0  # prior minutes for per-minute rate shrinkage toward the league rate
LEAGUE_DEFAULT = {"pts": 0.45, "reb": 0.17, "ast": 0.10}
TEAM_DEFAULT = {"pf": 112.0, "reb": 44.0, "ast": 26.0}

# Form and pace diffs were tested and dropped: Elo already summarises recent margin, and with ~700 training
# games the collinear extras only added noise (holdout Brier 0.1927 with them vs 0.1792 without).
# They stay in game_design() for inspection.
GAME_FEATURES = ["elo_diff", "rest_home", "rest_away", "b2b_home", "b2b_away"]

MIN_FEATURES = ["min5", "min10p", "min20", "mincum", "start10", "gap_days"]
RATE_FEATURES = [f"{s}_{w}" for s in STATS for w in ("r5", "r20", "rcum")]
BASE_FEATURES = [f"{s}_{w}" for s in STATS for w in ("base", "l10", "std20")]
CONTEXT_FEATURES = ["home", "team_rest", "team_b2b", "team_form", "opp_form", "opp_def_pts", "opp_def_reb",
                    "opp_def_ast", "opp_pace", "team_pace", "log_prior"]
PLAYER_FEATURES = MIN_FEATURES + RATE_FEATURES + BASE_FEATURES + CONTEXT_FEATURES
MINUTES_FEATURES = MIN_FEATURES + ["home", "team_rest", "team_b2b", "team_form", "opp_form", "log_prior"]


# ------------------------------------------------------------------ team level

def _pre_sum(g, col: str, win: int) -> pd.Series:
    return g[col].transform(lambda s: s.rolling(win, min_periods=1).sum().shift(1)).fillna(0.0)


def _pre_cnt(g, col: str, win: int) -> pd.Series:
    return g[col].transform(lambda s: s.rolling(win, min_periods=1).count().shift(1)).fillna(0.0)


def team_long(teams: pd.DataFrame, players: pd.DataFrame) -> pd.DataFrame:
    """One row per (game, team) with pre-game form, rest, pace and opponent-allowed levels.

    teams needs: game_id, order, date, season, home_id, away_id, home_score, away_score (NaN for upcoming).
    """
    t = teams
    cols = ["game_id", "order", "date", "season"]
    home = t[cols].assign(team_id=t["home_id"], opp_id=t["away_id"], pf=t["home_score"], pa=t["away_score"], is_home=1)
    away = t[cols].assign(team_id=t["away_id"], opp_id=t["home_id"], pf=t["away_score"], pa=t["home_score"], is_home=0)
    long = pd.concat([home, away], ignore_index=True)
    tot = (players[players["game_id"].isin(t["game_id"])].groupby(["game_id", "team_id"])[["reb", "ast"]].sum().reset_index())
    long = long.merge(tot, on=["game_id", "team_id"], how="left")
    final = long["pf"].notna()
    long.loc[~final, ["reb", "ast"]] = np.nan
    opp = long[["game_id", "team_id", "reb", "ast"]].rename(columns={"team_id": "opp_id", "reb": "reb_allowed", "ast": "ast_allowed"})
    long = long.merge(opp, on=["game_id", "opp_id"], how="left")
    long = long.sort_values(["team_id", "order"]).reset_index(drop=True)
    long["dt"] = pd.to_datetime(long["date"])
    long["margin"] = long["pf"] - long["pa"]
    long["total"] = long["pf"] + long["pa"]

    # league averages from games strictly before this one
    per_game = long.groupby("order").agg(pf=("pf", "sum"), reb=("reb", "sum"), ast=("ast", "sum"), n=("pf", "count"))
    cum = per_game.cumsum().shift(1)
    lg = {k: (cum[k] / cum["n"]).reindex(long["order"]).to_numpy() for k in ("pf", "reb", "ast")}
    for k, v in lg.items():
        long[f"lg_{k}"] = np.where(np.isfinite(v), v, TEAM_DEFAULT[k])

    g = long.groupby("team_id", sort=False)
    prev = g["dt"].shift(1)
    long["rest"] = (long["dt"] - prev).dt.days.clip(lower=0, upper=7).fillna(7)
    long["b2b"] = (long["rest"] <= 1).astype(int)

    cnt10 = _pre_cnt(g, "margin", 10)
    long["form_l10"] = _pre_sum(g, "margin", 10) / (cnt10 + 3.0)
    gs = long.groupby(["team_id", "season"], sort=False)
    s_sum = gs["margin"].transform(lambda s: s.cumsum().shift(1)).fillna(0.0)
    s_cnt = gs["margin"].transform(lambda s: s.notna().cumsum().shift(1)).fillna(0.0)
    long["form_season"] = s_sum / (s_cnt + 5.0)
    long["pace_l10"] = (_pre_sum(g, "total", 10) + 3.0 * 2 * long["lg_pf"]) / (cnt10 + 3.0) - 2 * long["lg_pf"]
    long["def_pts_l10"] = (_pre_sum(g, "pa", 10) + 3.0 * long["lg_pf"]) / (cnt10 + 3.0) - long["lg_pf"]
    long["def_reb_l10"] = (_pre_sum(g, "reb_allowed", 10) + 3.0 * long["lg_reb"]) / (_pre_cnt(g, "reb_allowed", 10) + 3.0) - long["lg_reb"]
    long["def_ast_l10"] = (_pre_sum(g, "ast_allowed", 10) + 3.0 * long["lg_ast"]) / (_pre_cnt(g, "ast_allowed", 10) + 3.0) - long["lg_ast"]
    long["n_prior"] = g.cumcount()
    return long


def game_design(teams: pd.DataFrame, long: pd.DataFrame, elo_diff: pd.Series) -> pd.DataFrame:
    """One row per game. elo_diff: Series indexed by game_id, the pre-game Elo gap with home edge."""
    keep = ["game_id", "form_l10", "form_season", "rest", "b2b", "pace_l10", "n_prior"]
    h = long[long["is_home"] == 1][keep].add_suffix("_h").rename(columns={"game_id_h": "game_id"})
    a = long[long["is_home"] == 0][keep].add_suffix("_a").rename(columns={"game_id_a": "game_id"})
    d = teams[["game_id", "order", "date", "season", "home_id", "away_id", "home_score", "away_score"]].merge(h, on="game_id").merge(a, on="game_id")
    d["elo_diff"] = d["game_id"].map(elo_diff)
    d["form10_diff"] = d["form_l10_h"] - d["form_l10_a"]
    d["formS_diff"] = d["form_season_h"] - d["form_season_a"]
    d["rest_home"], d["rest_away"] = d["rest_h"], d["rest_a"]
    d["b2b_home"], d["b2b_away"] = d["b2b_h"], d["b2b_a"]
    d["pace_sum"] = d["pace_l10_h"] + d["pace_l10_a"]
    d["n_min"] = d[["n_prior_h", "n_prior_a"]].min(axis=1)
    d["home_win"] = np.where(d["home_score"].notna(), (d["home_score"] > d["away_score"]).astype(float), np.nan)
    d["margin"] = d["home_score"] - d["away_score"]
    return d.sort_values("order").reset_index(drop=True)


# ------------------------------------------------------------------ player level

def _played_feature(df: pd.DataFrame, played: pd.Series, values: pd.Series, fn) -> pd.Series:
    """Apply fn within each player over played games only, then carry the value across missed games.

    The result at row i is fn over played games strictly before i."""
    sub = pd.DataFrame({"pid": df["player_id"], "v": values}).loc[played]
    after = sub.groupby("pid", sort=False)["v"].transform(fn).reindex(df.index)
    by = df["player_id"]
    return after.groupby(by, sort=False).ffill().groupby(by, sort=False).shift(1)


def player_design(players: pd.DataFrame, long: pd.DataFrame) -> pd.DataFrame:
    """One row per player-game with every feature the models use. players needs an `order` column."""
    df = build_features(players)
    played = df["min"].notna()

    per_game = df.groupby("order")[STATS + ["min"]].sum()
    cum = per_game.cumsum().shift(1)
    lg_rate = {c: np.where((cum["min"] > 0).reindex(df["order"]).to_numpy(),
                           (cum[c] / cum["min"]).reindex(df["order"]).to_numpy(), LEAGUE_DEFAULT[c]) for c in STATS}

    mins = df["min"]
    df["min5"] = _played_feature(df, played, mins, lambda s: s.rolling(5, min_periods=1).mean())
    df["min10p"] = _played_feature(df, played, mins, lambda s: s.rolling(10, min_periods=1).mean())
    df["min20"] = _played_feature(df, played, mins, lambda s: s.rolling(20, min_periods=1).mean())
    df["mincum"] = _played_feature(df, played, mins, lambda s: s.expanding(min_periods=1).mean())
    df["start10"] = _played_feature(df, played, df["starter"].astype(float), lambda s: s.rolling(10, min_periods=1).mean())
    day_no = (pd.to_datetime(df["date"]) - pd.Timestamp("2020-01-01")).dt.days.astype(float)
    last_played = _played_feature(df, played, day_no, lambda s: s)
    df["gap_days"] = (day_no - last_played).clip(0, 60)

    for c in STATS:
        for w, nm in ((5, "r5"), (20, "r20"), (None, "rcum")):
            if w:
                s_sum = _played_feature(df, played, df[c], lambda s, w=w: s.rolling(w, min_periods=1).sum())
                m_sum = _played_feature(df, played, mins, lambda s, w=w: s.rolling(w, min_periods=1).sum())
            else:
                s_sum = _played_feature(df, played, df[c], lambda s: s.cumsum())
                m_sum = _played_feature(df, played, mins, lambda s: s.cumsum())
            s_sum, m_sum = s_sum.fillna(0.0), m_sum.fillna(0.0)
            df[f"{c}_{nm}"] = (s_sum + M0 * lg_rate[c]) / (m_sum + M0)

    own = long[["game_id", "team_id", "rest", "b2b", "form_l10", "pace_l10"]].rename(
        columns={"rest": "team_rest", "b2b": "team_b2b", "form_l10": "team_form", "pace_l10": "team_pace"})
    opp = long[["game_id", "team_id", "form_l10", "pace_l10", "def_pts_l10", "def_reb_l10", "def_ast_l10"]].rename(
        columns={"team_id": "opp_id", "form_l10": "opp_form", "pace_l10": "opp_pace", "def_pts_l10": "opp_def_pts",
                 "def_reb_l10": "opp_def_reb", "def_ast_l10": "opp_def_ast"})
    df = df.merge(own, on=["game_id", "team_id"], how="left").merge(opp, on=["game_id", "opp_id"], how="left")
    df["log_prior"] = np.log1p(df["n_prior"])
    return df


def player_sets(df: pd.DataFrame) -> pd.DataFrame:
    """Rows the models are trained on and scored on: the same rotation filter the baseline always used."""
    return eligible(df)
