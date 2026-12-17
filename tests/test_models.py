"""Model fairness and leakage. All three contenders share rows, cutoffs and features."""

import numpy as np
import pandas as pd
import pytest

from pipeline import backtest, ingest, predict
from pipeline import models as M
from pipeline.design import GAME_FEATURES, PLAYER_FEATURES

CUT = "2026-12-01"   # a date inside the data; everything strictly after it is poisoned


@pytest.fixture(scope="module")
def cache():
    return ingest.load_cache()


@pytest.fixture(scope="module")
def frames(cache):
    return predict.build_frames(*cache)


@pytest.fixture(scope="module")
def poisoned_frames(cache):
    teams, players = cache
    t, p = teams.copy(), players.copy()
    t.loc[t["date"] > CUT, ["home_score", "away_score"]] = [150.0, 3.0]
    late = p["date"] > CUT
    for c in ("pts", "reb", "ast", "min", "stl", "blk", "tov"):
        p.loc[late, c] = p.loc[late, c] * 1000 + 777
    return predict.build_frames(t, p)


def test_features_for_past_rows_ignore_the_future(frames, poisoned_frames):
    """Rows dated on or before CUT must have identical features when every later game is corrupted."""
    for name, a, b, cols in (("games", frames.gd, poisoned_frames.gd, GAME_FEATURES),
                             ("players", frames.el, poisoned_frames.el, PLAYER_FEATURES)):
        key = "game_id" if name == "games" else ["game_id", "player_id"]
        a = a[a["date"] <= CUT].set_index(key).sort_index()
        b = b[b["date"] <= CUT].set_index(key).sort_index()
        assert len(a) > 100
        pd.testing.assert_frame_equal(a[cols], b[cols], check_exact=False, rtol=1e-9)


def test_training_sets_are_strictly_before_the_fit_date(frames):
    for d in ("2026-11-10", "2026-12-01", "2026-12-16"):
        g, p = predict.training_sets(frames, d)
        assert len(g) and len(p)
        assert (g["date"] < d).all() and (p["date"] < d).all()
        assert g["home_win"].notna().all() and p["min"].notna().all()
        backtest.leak_free_check(frames, d)


def test_training_window_never_reaches_before_since(frames):
    g, p = predict.training_sets(frames, "2026-12-01", since="2026-11-01")
    assert g["date"].min() >= "2026-11-01" and p["date"].min() >= "2026-11-01"


def test_walk_forward_blocks_fit_on_the_past_only():
    dates = ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-05"]
    blocks = backtest.refit_blocks(dates, 1)
    assert [b[0] for b in blocks] == dates                     # daily refit: each date is its own block
    assert all(d >= fit for fit, ds in blocks for d in ds)     # a block never scores before its fit date
    weekly = backtest.refit_blocks(dates, 3)
    assert weekly == [("2026-12-01", ["2026-12-01", "2026-12-02", "2026-12-03"]), ("2026-12-05", ["2026-12-05"])]  # 3 day blocks


@pytest.mark.parametrize("name", ["baseline", "statistical", "mlp"])
def test_predictions_do_not_depend_on_data_after_the_fit_date(frames, poisoned_frames, name):
    """Fit on rows before CUT in the clean and the corrupted world. Predictions for games on CUT must match."""
    preds = []
    for f in (frames, poisoned_frames):
        g_tr, p_tr = predict.training_sets(f, CUT)
        m = M.make(name).fit(g_tr, p_tr)
        gq, pq = f.gd[f.gd["date"] == CUT], f.el[f.el["date"] == CUT]
        assert len(gq) and len(pq)
        gp = m.predict_games(gq)
        pp = m.predict_players(pq)
        preds.append((gp["home_prob"].to_numpy(), gp["margin"].to_numpy(), {s: pp[s]["pred"].to_numpy() for s in pp}))
    (p0, m0, pl0), (p1, m1, pl1) = preds
    assert np.allclose(p0, p1, atol=1e-6) and np.allclose(m0, m1, atol=1e-5)
    for s in pl0:
        assert np.allclose(pl0[s], pl1[s], atol=1e-5)


def test_every_model_returns_probabilities_and_ordered_intervals(frames):
    g_tr, p_tr = predict.training_sets(frames, "2026-12-01")
    gq, pq = frames.gd[frames.gd["date"] == "2026-12-01"], frames.el[frames.el["date"] == "2026-12-01"]
    for name in M.MODEL_IDS:
        m = M.make(name).fit(g_tr, p_tr)
        gp = m.predict_games(gq)
        assert gp["home_prob"].between(0, 1).all() and np.isfinite(gp["margin"]).all()
        for s, d in m.predict_players(pq).items():
            assert (d["low"] <= d["pred"] + 1e-9).all() and (d["pred"] <= d["high"] + 1e-9).all()
            assert (d["low"] >= 0).all() and np.isfinite(d[["pred", "low", "high"]].to_numpy()).all()


def test_every_model_has_a_version_and_the_baseline_is_first():
    assert M.MODEL_IDS[0] == M.BASELINE == "baseline"
    assert set(M.VERSIONS) == set(M.MODEL_IDS)
    for kind in (0, 1):  # game version, player version: no two models share one
        assert len({M.VERSIONS[n][kind] for n in M.MODEL_IDS}) == len(M.MODEL_IDS)


def test_statistical_interval_is_close_to_80_percent_on_a_holdout(frames):
    """Fit before 2026-11-16, score the next 30 days. An 80 percent interval should cover roughly 80 percent."""
    g_tr, p_tr = predict.training_sets(frames, "2026-11-16")
    m = M.make("statistical").fit(g_tr, p_tr)
    pq = frames.el[(frames.el["date"] >= "2026-11-16") & (frames.el["date"] <= "2026-12-16") & frames.el["min"].notna()]
    pp = m.predict_players(pq)
    for s in ("pts", "reb", "ast"):
        cov = float(((pq[s].to_numpy() >= pp[s]["low"].to_numpy()) & (pq[s].to_numpy() <= pp[s]["high"].to_numpy())).mean())
        assert 0.70 <= cov <= 0.90, (s, cov)


def test_elo_baseline_matches_the_elo_module(frames, cache):
    """The baseline model is Elo, not a re-implementation that could drift."""
    from pipeline import elo
    teams, _ = predict.prepare(*cache)
    eg, _ = elo.walk_forward(teams)
    g_tr, p_tr = predict.training_sets(frames, "2026-12-01")
    base = M.make("baseline").fit(g_tr, p_tr)
    gq = frames.gd[frames.gd["date"] == "2026-12-05"]
    got = base.predict_games(gq).set_index(gq["game_id"])["home_prob"]
    want = eg.set_index("game_id").loc[got.index, "home_prob"]
    assert np.allclose(got.to_numpy(), want.to_numpy(), atol=1e-9)
