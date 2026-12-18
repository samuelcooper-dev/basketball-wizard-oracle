"""Calibration, two-level injury scale and clustered bootstrap."""
import numpy as np
import pandas as pd

from pipeline import ablation, calibration, injuries, injury_hist


def _hist(n=300, seed=0):
    rng = np.random.default_rng(seed)
    p = rng.uniform(0.15, 0.9, n)
    y = (rng.uniform(size=n) < 0.5 + 0.5 * (p - 0.5)).astype(float)  # overconfident on purpose
    dates = pd.date_range("2026-01-01", periods=n // 3 + 1).strftime("%Y-%m-%d").tolist()
    return pd.DataFrame({"date": np.repeat(dates, 3)[:n], "p_raw": p, "y": y})


def test_calibration_ignores_the_scored_period():
    hist = _hist()
    target = pd.DataFrame({"date": ["2026-06-01"] * 20 + ["2026-06-02"] * 20, "p_raw": np.linspace(0.1, 0.9, 40), "y": [1.0] * 40})
    a, _ = calibration.walk_forward(hist, target)
    # Change the outcomes of the target rows on the later date: the earlier date's calibrated values cannot move,
    # and neither can any value on its own date (a date never fits on itself).
    target2 = target.copy()
    target2.loc[20:, "y"] = 0.0
    b, _ = calibration.walk_forward(hist, target2)
    assert np.allclose(a[:20], b[:20]) and np.allclose(a[20:], b[20:])
    # Corrupting history dated after the scored rows changes nothing.
    future = pd.DataFrame({"date": ["2026-07-01"] * 50, "p_raw": 0.5, "y": 1.0})
    c, _ = calibration.walk_forward(pd.concat([hist, future], ignore_index=True), target)
    assert np.allclose(a, c)


def test_platt_shrinks_overconfidence_and_small_samples_pass_through():
    h = _hist(600)
    pl = calibration.Platt.fit(h["p_raw"].to_numpy(), h["y"].to_numpy())
    assert pl.active and pl.a < 1.0
    assert not calibration.Platt.fit(h["p_raw"].to_numpy()[:50], h["y"].to_numpy()[:50]).active
    p = np.array([0.3, 0.6])
    assert np.array_equal(calibration.Platt().apply(p), p)


def test_official_five_levels_map_to_espn_two():
    assert injuries.two_level("out") == "out"
    assert {injuries.two_level(s) for s in ("probable", "questionable", "doubtful", "day-to-day")} == {"day-to-day"}
    assert injuries.two_level("available") is None
    hist = pd.DataFrame({"game_id": ["1"] * 4, "player_id": [1, 2, 3, 4], "team_id": [9] * 4,
                         "status": ["out", "doubtful", "probable", "questionable"], "asof": ["x"] * 4})
    st = injury_hist.hist_game_states(hist)
    assert sorted(st["code"]) == [2, 2, 2, 4]


def test_cluster_bootstrap_is_wider_when_lines_in_a_game_share_a_shock():
    rng = np.random.default_rng(1)
    games = np.repeat(np.arange(100), 20)
    d = np.repeat(rng.normal(0, 1, 100), 20) + rng.normal(0, 0.1, 2000)  # lines move together within a game
    boot = ablation.cluster_bootstrap(d, games, b=800)
    naive = d.std(ddof=1) / np.sqrt(len(d))
    assert boot.std() > 3 * naive
