"""Baseline player features. Every feature at a row uses only games strictly before that row.

Baselines (SPEC: "every model must beat these or it does not ship"):
  season average : mean of the player's prior games this season (falls back to the last 20 games
                   across seasons while the player has fewer than MIN_SEASON_GAMES this season)
  last 10 average: mean of the player's previous 10 games
The Phase 1 shipped prediction is the season average. It is a baseline, not a trained model.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

STATS = ["pts", "reb", "ast"]
MIN_SEASON_GAMES = 5
MIN_PRIOR_GAMES = 8       # total prior games needed to be predicted at all
MIN_MINUTES_L10 = 15.0    # rotation players only
MAX_PER_TEAM = 9


def build_features(rows: pd.DataFrame) -> pd.DataFrame:
    """rows: player-game rows sorted chronologically, one per player per game.

    A row with dnp == 1 or NaN stats is a non-appearance and never enters an average.
    Placeholder rows for future games (all stats NaN) get features from prior real games only.
    """
    df = rows.copy()
    df["_played"] = (df["dnp"] == 0) & (df["min"] > 0)
    for c in STATS + ["min"]:
        df.loc[~df["_played"], c] = np.nan
    df = df.sort_values(["player_id", "order"]).reset_index(drop=True)

    g_player = df.groupby("player_id", sort=False)
    g_season = df.groupby(["player_id", "season"], sort=False)

    df["n_prior"] = g_player["_played"].transform(lambda s: s.cumsum().shift(1, fill_value=0))
    df["n_season_prior"] = g_season["_played"].transform(lambda s: s.cumsum().shift(1, fill_value=0))

    for c in STATS:
        df[f"{c}_season"] = g_season[c].transform(lambda s: s.expanding(min_periods=1).mean().shift(1))
        df[f"{c}_l20"] = g_player[c].transform(lambda s: s.rolling(20, min_periods=3).mean().shift(1))
        df[f"{c}_l10"] = g_player[c].transform(lambda s: s.rolling(10, min_periods=3).mean().shift(1))
        df[f"{c}_std20"] = g_player[c].transform(lambda s: s.rolling(20, min_periods=5).std().shift(1))
        use_season = df["n_season_prior"] >= MIN_SEASON_GAMES
        df[f"{c}_base"] = np.where(use_season, df[f"{c}_season"], df[f"{c}_l20"])
    df["min_l10"] = g_player["min"].transform(lambda s: s.rolling(10, min_periods=3).mean().shift(1))
    return df.drop(columns=["_played"])


def eligible(df: pd.DataFrame) -> pd.DataFrame:
    """Rotation filter: enough history, 15+ minutes recently, top MAX_PER_TEAM per team per game."""
    ok = df[(df["n_prior"] >= MIN_PRIOR_GAMES) & (df["min_l10"] >= MIN_MINUTES_L10)].copy()
    ok = ok.dropna(subset=[f"{c}_base" for c in STATS] + [f"{c}_std20" for c in STATS])
    ok["_rank"] = ok.groupby(["game_id", "team_id"])["min_l10"].rank(method="first", ascending=False)
    return ok[ok["_rank"] <= MAX_PER_TEAM].drop(columns=["_rank"])
