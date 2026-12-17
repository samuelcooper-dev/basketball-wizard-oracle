import numpy as np
import pandas as pd
import pytest

from pipeline import elo, ingest, predict
from pipeline.features import build_features


@pytest.fixture(scope="module")
def data():
    teams, players = ingest.load_cache()
    return predict.prepare(teams, players)


def test_features_never_see_the_future(data):
    """Corrupt every row after a target game. Features for that game must not change."""
    teams, players = data
    feats = build_features(players)
    cols = ["n_prior", "pts_base", "reb_base", "ast_base", "pts_l10", "pts_std20", "min_l10"]
    for target_order in [int(len(teams) * f) for f in (0.3, 0.6, 0.95)]:
        poisoned = players.copy()
        future = poisoned["order"] > target_order
        for c in ["pts", "reb", "ast", "min"]:
            poisoned.loc[future, c] = poisoned.loc[future, c] * 1000 + 777
        pf = build_features(poisoned)
        a = feats[feats["order"] == target_order].set_index("player_id")[cols].sort_index()
        b = pf[pf["order"] == target_order].set_index("player_id")[cols].sort_index()
        pd.testing.assert_frame_equal(a, b)


def test_features_exclude_the_game_itself(data):
    teams, players = data
    feats = build_features(players)
    one = feats[feats["n_prior"] == 0]
    assert one["pts_l10"].isna().all()


def test_elo_predicts_before_it_learns():
    e = elo.Elo()
    p, m = e.predict(1, 2, 2027)
    assert p > 0.5 and m > 0  # home edge only, equal ratings
    e.update(1, 2, 100, 90, 2027)
    assert e.ratings[1] > 1500 > e.ratings[2]
    assert abs((e.ratings[1] - 1500) + (e.ratings[2] - 1500)) < 1e-9  # zero sum


def test_walk_forward_is_leak_free(data):
    teams, _ = data
    full, _ = elo.walk_forward(teams)
    cut = len(teams) // 2
    half, _ = elo.walk_forward(teams.iloc[:cut])
    # predictions for the first half do not depend on the second half
    assert np.allclose(full["home_prob"].iloc[:cut].values, half["home_prob"].values)
