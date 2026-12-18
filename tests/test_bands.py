"""Rolling Versus bands: game-clustered bootstrap, common rows only, paired gap vs the baseline."""
import numpy as np
import pandas as pd

from pipeline import bands

MODELS = ["baseline", "statistical", "mlp"]


def frames(n_dates=6, per_date=6, seed=1, shift=0.0):
    rng = np.random.default_rng(seed)
    g, p = [], []
    gid = 0
    for d in range(n_dates):
        for _ in range(per_date):
            gid += 1
            date = f"2026-11-{d + 1:02d}"
            base = rng.uniform(0.1, 0.4)
            for m in MODELS:
                g.append({"date": date, "game_id": str(gid), "model": m, "brier": base + (shift if m == "mlp" else 0.0)})
                for stat in ("pts", "reb", "ast"):
                    for k in range(4):
                        p.append({"date": date, "game_id": str(gid), "model": m, "stat": stat, "ae": rng.uniform(1, 6) + (shift if m == "mlp" else 0.0)})
    return pd.DataFrame(g), pd.DataFrame(p)


def test_band_contains_point_and_is_deterministic():
    g, p = frames()
    a = bands.build(g, p, MODELS, 3, b=300)
    b = bands.build(g, p, MODELS, 3, b=300)
    assert a == b
    m = a["metrics"]["brier"]["models"]["baseline"]
    for v, lo, hi in zip(m["value"], m["lo"], m["hi"]):
        assert lo <= v <= hi


def test_identical_models_have_zero_gap_and_are_within_noise():
    g, p = frames(shift=0.0)
    # make statistical identical to baseline
    out = bands.build(g, p, MODELS, 3, b=300)
    gap = out["metrics"]["brier"]["vs_baseline"]["mlp"]
    assert all(d == 0 for d in gap["diff"] if d is not None)
    assert all(w for w in gap["within_noise"] if w is not None)


def test_a_constant_shift_is_clear_of_zero():
    g, p = frames(shift=0.2)
    out = bands.build(g, p, MODELS, 3, b=300)
    gap = out["metrics"]["brier"]["vs_baseline"]["mlp"]
    assert all(not w for w in gap["within_noise"] if w is not None)
    assert all(d > 0 for d in gap["diff"] if d is not None)  # worse than baseline


def test_window_matches_series_rule_and_uses_whole_games():
    g, p = frames(n_dates=5)
    out = bands.build(g, p, MODELS, 2, b=100)
    # window of 2 dates x 6 games
    assert out["n_games"]["brier"][3] == 12
    assert out["n_games"]["brier"][0] == 6
    assert out["bootstrap"]["unit"] == "whole games"
