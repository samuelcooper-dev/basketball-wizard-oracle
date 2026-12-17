"""Elo ratings for team win probability and margin. A rating system, not a trained model.

Parameters follow the common public Elo recipe for the NBA: K=20, home edge 100 points,
margin-of-victory multiplier, 25% regression toward 1505 each new season.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pandas as pd

K = 20.0
HOME_EDGE = 100.0
MEAN_RATING = 1505.0
CARRYOVER = 0.75
ELO_PER_POINT = 28.0   # elo difference that equals one point of expected margin


def from_diff(diff: float) -> tuple[float, float]:
    """(P(home wins), expected home margin) from a rating gap."""
    return 1.0 / (1.0 + 10 ** (-diff / 400.0)), diff / ELO_PER_POINT


@dataclass
class Elo:
    ratings: dict[int, float] = field(default_factory=dict)
    season: int | None = None

    def _r(self, team: int) -> float:
        return self.ratings.get(team, 1500.0)

    def _new_season(self, season: int) -> None:
        if self.season is not None and season != self.season:
            for t, r in self.ratings.items():
                self.ratings[t] = CARRYOVER * r + (1 - CARRYOVER) * MEAN_RATING
        self.season = season

    def diff(self, home: int, away: int, season: int | None = None) -> float:
        """Pre-game rating gap including the home edge. Does not change state."""
        if season is not None and self.season is not None and season != self.season:
            # first game of a new season: apply the regression to a copy of the two teams
            rh = CARRYOVER * self._r(home) + (1 - CARRYOVER) * MEAN_RATING
            ra = CARRYOVER * self._r(away) + (1 - CARRYOVER) * MEAN_RATING
        else:
            rh, ra = self._r(home), self._r(away)
        return rh + HOME_EDGE - ra

    def predict(self, home: int, away: int, season: int | None = None) -> tuple[float, float]:
        """(P(home wins), expected home margin). Does not change state."""
        return from_diff(self.diff(home, away, season))

    def update(self, home: int, away: int, home_score: int, away_score: int, season: int) -> None:
        self._new_season(season)
        rh, ra = self._r(home), self._r(away)
        diff = rh + HOME_EDGE - ra
        p_home = 1.0 / (1.0 + 10 ** (-diff / 400.0))
        home_won = home_score > away_score
        margin = abs(home_score - away_score)
        winner_diff = diff if home_won else -diff
        mult = ((margin + 3.0) ** 0.8) / (7.5 + 0.006 * winner_diff)
        shift = K * mult * ((1.0 if home_won else 0.0) - p_home)
        self.ratings[home] = rh + shift
        self.ratings[away] = ra - shift


def walk_forward(games: pd.DataFrame) -> tuple[pd.DataFrame, Elo]:
    """games: final games sorted by tipoff. Returns pre-game predictions for every game, plus final state.

    Each row's prediction is made before that game's result updates the ratings.
    """
    elo = Elo()
    out = []
    for g in games.itertuples(index=False):
        d = elo.diff(g.home_id, g.away_id, g.season)
        p, m = from_diff(d)
        out.append((g.game_id, p, m, d))
        elo.update(g.home_id, g.away_id, g.home_score, g.away_score, g.season)
    return pd.DataFrame(out, columns=["game_id", "home_prob", "pred_margin", "elo_diff"]), elo
