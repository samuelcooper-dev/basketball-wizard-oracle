import numpy as np
from pipeline.live_eval import elapsed_min, game_states, golden_cases, parse_clock, win_prob, win_prob_vec


def test_tipoff_equals_pregame():
    for p in (0.2, 0.5, 0.73):
        assert abs(win_prob(0, 48, p, 2.0) - p) < 1e-9


def test_monotone_in_margin_and_certain_late():
    a = [win_prob(m, 20, 0.5, 2.0) for m in (-10, -3, 0, 3, 10)]
    assert a == sorted(a)
    assert win_prob(12, 0.5, 0.3, 2.0) > 0.99


def test_prior_fades():
    # same tied score: early the prior matters, with 1 minute left it barely does
    assert abs(win_prob(0, 47, 0.8, 2.0) - 0.8) < 0.05
    assert abs(win_prob(0, 1, 0.8, 2.0) - 0.5) < 0.12


def test_vector_matches_scalar():
    m, t, p = np.array([3.0, -7, 0]), np.array([30.0, 5, 48]), np.array([0.4, 0.6, 0.55])
    v = win_prob_vec(m, t, p, 2.1)
    assert np.allclose(v, [win_prob(*x, 2.1) for x in zip(m, t, p)], atol=1e-9)


def test_clock_parsing():
    assert parse_clock("7:32") == 452 and parse_clock("39.1") == 39.1
    assert elapsed_min(1, "12:00") == 0 and abs(elapsed_min(3, "6:00") - 30) < 1e-9 and abs(elapsed_min(5, "5:00") - 48) < 1e-9


def test_game_states_use_only_past_plays():
    def pl(per, clk, h, a):
        return {"period": {"number": per}, "clock": {"displayValue": clk}, "homeScore": h, "awayScore": a}
    s = game_states({"plays": [pl(1, "12:00", 0, 0), pl(1, "6:00", 5, 2), pl(4, "0:00", 90, 95)]})
    assert s["margins"][0] == 0 and s["margins"][5] == 0 and s["margins"][6] == 3 and s["margins"][47] == 3
    assert s["final_margin"] == -5 and s["ot"] is False


def test_golden_is_stable():
    g = golden_cases(2.0)
    assert len(g) == 8 and all(0.001 <= c["p"] <= 0.999 for c in g)
