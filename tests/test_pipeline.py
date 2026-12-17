import json

import numpy as np
import pandas as pd
import pytest

from pipeline import elo, ingest, ledger, predict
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


def test_tolerance_floor_and_pct():
    assert ledger.tolerance("pts", 30) == pytest.approx(6.0)   # 20%
    assert ledger.tolerance("pts", 5) == 2.0                    # floor
    assert ledger.tolerance("reb", 12) == pytest.approx(3.0)   # 25%
    assert ledger.tolerance("ast", 4) == 2.0                    # floor


def test_player_grading_and_void():
    rec = {"pred": 20.0, "low": 15.0, "high": 25.0, "base_season": 20.0, "base_l10": 21.0}
    win = ledger.player_row("2026-12-01", "g1", 1, "AAA", 9, "X", "pts", rec, 24.0, "m", "live", "t")
    loss = ledger.player_row("2026-12-01", "g1", 1, "AAA", 9, "X", "pts", rec, 25.0, "m", "live", "t")
    void = ledger.player_row("2026-12-01", "g1", 1, "AAA", 9, "X", "pts", rec, None, "m", "live", "t")
    i = ledger.IDX["result"]
    assert (win[i], loss[i], void[i]) == ("win", "loss", "void")  # 24 is inside 20+-4, 25 is not


def test_game_grading_picks_the_favourite():
    home, away = {"id": 1, "abbr": "HHH"}, {"id": 2, "abbr": "AAA"}
    r = ledger.game_row("d", "g", home, away, 0.7, 5.0, 100, 90, "m", "live", "t")
    assert r[ledger.IDX["result"]] == "win" and r[ledger.IDX["subject"]] == "HHH"
    r = ledger.game_row("d", "g", home, away, 0.4, -2.0, 100, 90, "m", "live", "t")
    assert r[ledger.IDX["result"]] == "loss" and r[ledger.IDX["subject"]] == "AAA"


def test_ledger_is_append_only(tmp_path):
    path = tmp_path / "ledger.json"
    home, away = {"id": 1, "abbr": "HHH"}, {"id": 2, "abbr": "AAA"}
    first = ledger.game_row("2026-12-01", "g1", home, away, 0.7, 5.0, 100, 90, "m", "live", "t")
    assert ledger.append_only(path, [first]) == 1
    # same id with a different (re-graded) result must be ignored, not rewritten
    changed = ledger.game_row("2026-12-01", "g1", home, away, 0.3, -5.0, 100, 90, "m", "live", "t2")
    second = ledger.game_row("2026-12-02", "g2", home, away, 0.6, 2.0, 80, 99, "m", "live", "t")
    assert ledger.append_only(path, [changed, second]) == 1
    rows = json.loads(path.read_text())["rows"]
    assert len(rows) == 2 and rows[0] == json.loads(json.dumps(first))


def test_accuracy_comes_only_from_ledger_rows():
    home, away = {"id": 1, "abbr": "HHH"}, {"id": 2, "abbr": "AAA"}
    rows = [ledger.game_row("d", "g1", home, away, 0.7, 5.0, 100, 90, "m", "live", "t"),
            ledger.game_row("d", "g2", home, away, 0.7, 5.0, 90, 100, "m", "live", "t")]
    acc = ledger.accuracy_section(rows)
    assert acc["games"]["record"] == {"wins": 1, "losses": 1, "voids": 0, "rate": 0.5}
    assert acc["games"]["brier"] == pytest.approx(((0.7 - 1) ** 2 + (0.7 - 0) ** 2) / 2, abs=1e-4)
