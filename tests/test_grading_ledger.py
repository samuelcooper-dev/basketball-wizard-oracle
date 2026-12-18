"""Display-time grading, the schema 2 ledger, migration and aggregates."""

import json

import numpy as np
import pandas as pd
import pytest

from pipeline import aggregates, grading, ledger

CFG = {
    "interval_level": 0.8,
    "stats": {
        "pts": {"headline": "interval", "secondary": "percent", "percent": {"pct": 0.20, "floor": 2}},
        "reb": {"headline": "interval", "secondary": "percent", "percent": {"pct": 0.25, "floor": 2}},
        "ast": {"headline": "percent", "secondary": "interval", "percent": {"pct": 0.25, "floor": 2}},
    },
}


# ------------------------------------------------------------------ grading

def test_real_tolerances_file_loads():
    cfg = grading.load_tolerances()
    assert set(cfg["stats"]) == {"pts", "reb", "ast"}


def test_percent_tolerance_floor_and_pct():
    assert grading.percent_tolerance(CFG, "pts", 30) == pytest.approx(6.0)
    assert grading.percent_tolerance(CFG, "pts", 5) == 2.0
    assert grading.percent_tolerance(CFG, "reb", 12) == pytest.approx(3.0)
    assert grading.percent_tolerance(CFG, "ast", 4) == 2.0


def test_interval_mode_is_inclusive_on_both_ends():
    g = lambda a: grading.grade_scalar(CFG, "player", "pts", 20.0, 15.0, 25.0, a, "interval")
    assert (g(15), g(25), g(20)) == ("win", "win", "win")
    assert (g(14), g(26)) == ("loss", "loss")


def test_percent_mode_uses_the_pct_and_the_floor():
    g = lambda pred, a: grading.grade_scalar(CFG, "player", "pts", pred, None, None, a, "percent")
    assert g(20.0, 24.0) == "win" and g(20.0, 24.5) == "loss"   # 20% of 20 = 4
    assert g(5.0, 7.0) == "win" and g(5.0, 7.5) == "loss"       # floor of 2 beats 20% of 5


def test_headline_and_secondary_follow_the_config():
    kw = dict(kind="player", stat="ast", pred=8.0, low=5.0, high=9.0, actual=9.5)
    assert grading.grade_scalar(CFG, mode="headline", **kw) == "win"    # ast headline is percent: 1.5 <= max(2, 2)
    assert grading.grade_scalar(CFG, mode="secondary", **kw) == "loss"  # interval: 9.5 > 9
    flipped = json.loads(json.dumps(CFG))
    flipped["stats"]["ast"].update(headline="interval", secondary="percent")
    assert grading.grade_scalar(flipped, mode="headline", **kw) == "loss"


def test_same_row_regrades_when_the_tolerance_changes():
    """The ledger stores no result, so changing the config changes the record without touching a row."""
    row = ledger.player_row("2026-12-01", "g1", 1, 2, 9, "pts", "baseline", "v", 20.0, 15.0, 25.0, 24.0, "live", "t")
    df = ledger.to_frame([row])
    assert grading.grade_frame(CFG, df, "percent").iloc[0] == "win"
    tight = json.loads(json.dumps(CFG))
    tight["stats"]["pts"]["percent"]["pct"] = 0.05
    tight["stats"]["pts"]["percent"]["floor"] = 0
    assert grading.grade_frame(tight, df, "percent").iloc[0] == "loss"


def test_game_grading_picks_the_favourite():
    g = lambda p, a: grading.grade_scalar(CFG, "game", "win", p, None, None, a)
    assert g(0.7, 1) == "win" and g(0.7, 0) == "loss"
    assert g(0.4, 0) == "win" and g(0.4, 1) == "loss"
    assert g(0.5, 1) == "win"  # 0.5 picks home


def test_missing_actual_is_a_void():
    assert grading.grade_scalar(CFG, "player", "pts", 20, 15, 25, None) == "void"
    assert grading.grade_scalar(CFG, "player", "pts", 20, 15, 25, float("nan")) == "void"
    assert grading.grade_scalar(CFG, "player", "pts", 20, None, None, 20, "interval") == "void"  # no interval stored


def test_vectorised_grading_matches_the_scalar_reference():
    rng = np.random.default_rng(0)
    n = 600
    pred = rng.uniform(0, 35, n)
    lo = np.maximum(0, pred - rng.uniform(2, 9, n))
    hi = pred + rng.uniform(2, 9, n)
    act = np.round(np.maximum(0, pred + rng.normal(0, 6, n)))
    stat = rng.choice(["pts", "reb", "ast"], n)
    df = pd.DataFrame({"kind": "player", "stat": stat, "pred": pred, "low": lo, "high": hi, "actual": act})
    df.loc[::17, "actual"] = np.nan
    games = pd.DataFrame({"kind": "game", "stat": "win", "pred": rng.uniform(0, 1, 50), "low": np.nan, "high": np.nan,
                          "actual": rng.integers(0, 2, 50).astype(float)})
    df = pd.concat([df, games], ignore_index=True)
    for mode in (None, "headline", "secondary", "interval", "percent"):
        fast = grading.grade_frame(CFG, df, mode)
        slow = [grading.grade_scalar(CFG, r.kind, r.stat, r.pred, None if pd.isna(r.low) else r.low,
                                     None if pd.isna(r.high) else r.high, None if pd.isna(r.actual) else r.actual, mode)
                for r in df.itertuples()]
        assert list(fast) == slow, mode


# ------------------------------------------------------------------ ledger

@pytest.fixture()
def tmp_ledger(tmp_path, monkeypatch):
    monkeypatch.setattr(ledger, "LEDGER_DIR", tmp_path / "ledger")
    monkeypatch.setattr(ledger, "INDEX_FILE", tmp_path / "ledger" / "index.json")
    return tmp_path


def test_rows_store_no_result_or_tolerance():
    assert not {"result", "tol", "conf"} & set(ledger.COLUMNS)
    assert {"model", "model_version", "pred", "low", "high", "actual"} <= set(ledger.COLUMNS)


def test_one_row_per_model_per_prediction():
    a = ledger.game_row("d", "g1", 1, 2, "baseline", "elo_v1", 0.6, 3.0, 100, 90, "live", "t")
    b = ledger.game_row("d", "g1", 1, 2, "mlp", "mlp_v1", 0.55, 2.0, 100, 90, "live", "t")
    assert ledger.row_id(a) != ledger.row_id(b)
    assert ledger.row_id(a) == ledger.row_id(ledger.game_row("d", "g1", 1, 2, "baseline", "elo_v2", 0.1, 0, 1, 2, "live", "t2"))


def test_ledger_is_append_only(tmp_ledger):
    first = ledger.game_row("2026-12-01", "g1", 1, 2, "baseline", "elo_v1", 0.7, 5.0, 100, 90, "live", "t")
    assert ledger.append_only("live", [first]) == 1
    changed = ledger.game_row("2026-12-01", "g1", 1, 2, "baseline", "elo_v1", 0.3, -5.0, 90, 100, "live", "t2")
    other_model = ledger.game_row("2026-12-01", "g1", 1, 2, "mlp", "mlp_v1", 0.3, -5.0, 100, 90, "live", "t")
    nxt_month = ledger.game_row("2027-01-02", "g2", 1, 2, "baseline", "elo_v1", 0.6, 2.0, 80, 99, "live", "t")
    assert ledger.append_only("live", [changed, other_model, nxt_month]) == 2
    rows = ledger.load("live")
    assert len(rows) == 3
    kept = [r for r in rows if r[ledger.IDX["model"]] == "baseline" and r[ledger.IDX["game_id"]] == "g1"][0]
    assert kept == json.loads(json.dumps(first))  # the original row is untouched
    assert ledger.months("live") == ["2026-12", "2027-01"]


def test_origin_mismatch_and_live_rebuild_are_refused(tmp_ledger):
    row = ledger.game_row("2026-12-01", "g1", 1, 2, "baseline", "elo_v1", 0.7, 5.0, 100, 90, "backfilled", None)
    with pytest.raises(ValueError):
        ledger.append_only("live", [row])
    with pytest.raises(ValueError):
        ledger.replace_origin("live", [row])


def test_game_and_player_rows_have_the_documented_shape():
    g = ledger.game_row("d", "g", 7, 9, "mlp", "mlp_v1", 0.61234, 4.567, 101, 99, "live", "t")
    assert (g[ledger.IDX["subject_id"]], g[ledger.IDX["opp_id"]], g[ledger.IDX["actual"]], g[ledger.IDX["margin_actual"]]) == (7, 9, 1, 2)
    p = ledger.player_row("d", "g", 7, 9, 55, "reb", "mlp", "mlp_v1", 6.0, 3.0, 10.0, None, "live", "t")
    assert p[ledger.IDX["actual"]] is None and p[ledger.IDX["stat"]] == "reb" and p[ledger.IDX["subject_id"]] == 55


def test_v1_migration_keeps_raw_values_and_the_backfilled_flag():
    teams = pd.DataFrame({"game_id": ["g1"], "home_id": [8], "away_id": [2]})
    v1_game = ["g1:game:win", "2026-10-20", "g1", "game", "win", 8, "DET", 8, "DET", 0.6526, None, None, 0.6526, None, None, 1, None,
               "win", 3.91, 8, "elo_v1", "backfilled", None]
    v1_player = ["g1:player:pts:9", "2026-10-20", "g1", "player", "pts", 2, "AAA", 9, "X", 20.0, 15.0, 25.0, 0.8, 20.0, 21.0, 24, 4.0,
                 "win", None, None, "season_avg_v1", "backfilled", None]
    assert len(v1_game) == len(v1_player) == len(ledger.V1_COLUMNS)
    g, p = ledger.migrate_v1_rows([v1_game, v1_player], teams)
    assert g == ["2026-10-20", "g1", "game", "win", 8, 8, 2, "baseline", "elo_v1", 0.6526, None, None, 1, 3.91, 8, "backfilled", None,
                 None, None, None, None]
    assert p[ledger.IDX["origin"]] == "backfilled" and p[ledger.IDX["model"]] == "baseline"
    assert p[ledger.IDX["model_version"]] == "season_avg_v1"
    assert (p[ledger.IDX["pred"]], p[ledger.IDX["low"]], p[ledger.IDX["high"]], p[ledger.IDX["actual"]]) == (20.0, 15.0, 25.0, 24)
    assert p[ledger.IDX["opp_id"]] == 8  # the player's team (2) is the away side, so the opponent is home


def test_sanitize_removes_nan():
    assert ledger.sanitize({"a": [float("nan"), 1.0], "b": float("inf")}) == {"a": [None, 1.0], "b": None}


# ------------------------------------------------------------------ aggregates

def _rows(n_games: int, models=("baseline", "mlp"), origin="live"):
    rows = []
    for i in range(n_games):
        home_win = i % 2
        for m in models:
            hi = 0.9 if m == "mlp" else 0.6   # both pick the right side, the mlp with more conviction
            p = hi if home_win else 1 - hi
            rows.append(ledger.game_row(f"2026-12-{1 + i % 28:02d}", f"g{i}", 1, 2, m, "v", p, 3.0, 100 if home_win else 90,
                                        90 if home_win else 100, origin, "t"))
    return rows


def test_accuracy_comes_only_from_ledger_rows():
    rows = [ledger.game_row("2026-12-01", "g1", 1, 2, "baseline", "v", 0.7, 5.0, 100, 90, "live", "t"),
            ledger.game_row("2026-12-01", "g2", 3, 4, "baseline", "v", 0.7, 5.0, 90, 100, "live", "t")]
    acc = aggregates.accuracy(rows, CFG)["models"]["baseline"]["games"]
    assert acc["record"] == {"wins": 1, "losses": 1, "voids": 0, "rate": 0.5}
    assert acc["brier"] == pytest.approx(((0.7 - 1) ** 2 + 0.7 ** 2) / 2, abs=1e-4)


def test_player_record_has_headline_and_secondary_modes():
    rows = [ledger.player_row("2026-12-01", "g1", 1, 2, 9, "pts", "baseline", "v", 20.0, 15.0, 25.0, 24.0, "live", "t"),
            ledger.player_row("2026-12-01", "g1", 1, 2, 10, "pts", "baseline", "v", 20.0, 15.0, 25.0, 12.0, "live", "t"),
            ledger.player_row("2026-12-01", "g1", 1, 2, 11, "pts", "baseline", "v", 20.0, 15.0, 25.0, None, "live", "t")]
    pts = aggregates.accuracy(rows, CFG)["models"]["baseline"]["players"]["pts"]
    assert (pts["headline"]["wins"], pts["headline"]["losses"]) == (1, 1)   # the DNP is not graded at all
    assert pts["mae"] == pytest.approx((4 + 8) / 2) and pts["coverage"] == 0.5


def test_no_winner_is_named_under_the_minimum():
    v = aggregates.versus(_rows(40), 100, 14)
    assert v["summary"]["metrics"]["game_brier"]["label"] == "too early"
    assert v["summary"]["headline"] == "too early"


def test_leader_needs_the_minimum_and_a_gap_bigger_than_noise():
    big = aggregates.versus(_rows(150), 100, 14)["summary"]["metrics"]["game_brier"]
    assert big["leader"] == "mlp" and big["label"] == "leading"
    # identical predictions can never produce a leader
    same = [ledger.game_row(f"2026-12-{1 + i % 28:02d}", f"g{i}", 1, 2, m, "v", 0.6, 3.0, 100, 90, "live", "t")
            for i in range(150) for m in ("baseline", "mlp")]
    assert aggregates.versus(same, 100, 14)["summary"]["metrics"]["game_brier"]["label"] == "within noise"


def test_versus_uses_only_rows_every_model_predicted():
    rows = _rows(10) + [ledger.game_row("2026-12-20", "extra", 1, 2, "baseline", "v", 0.9, 3.0, 100, 90, "live", "t")]
    v = aggregates.versus(rows, 100, 14)
    assert v["n_games"] == 10  # the baseline-only game is excluded from the comparison
    assert aggregates.accuracy(rows, CFG)["models"]["baseline"]["games"]["record"]["wins"] + \
        aggregates.accuracy(rows, CFG)["models"]["baseline"]["games"]["record"]["losses"] == 11


def test_rolling_series_matches_a_direct_computation():
    rows = _rows(60)
    v = aggregates.versus(rows, 100, 7)
    pts = v["series"]["models"]["mlp"]
    g, _ = aggregates.graded_frames(rows)
    g = g[g["model"] == "mlp"]
    last = pts["date"][-1]
    window = g[(g["date"] > (pd.Timestamp(last) - pd.Timedelta(days=7)).strftime("%Y-%m-%d")) & (g["date"] <= last)]
    assert pts["roll_brier"][-1] == pytest.approx(window["brier"].mean(), abs=1e-4)
    assert pts["cum_brier"][-1] == pytest.approx(g["brier"].mean(), abs=1e-4)


# ------------------------------------------------------------------ live grading of stored predictions

def _record(models=("baseline", "mlp")):
    meta = {m: {"game_version": f"{m}_g", "player_version": f"{m}_p", "made_at": "2026-12-01T09:00:00+00:00"} for m in models}
    return {"game_id": "g1", "date": "2026-12-01", "home": {"id": 1}, "away": {"id": 2}, "models": meta,
            "game": {m: {"home_win_prob": 0.6, "pred_margin": 2.0} for m in models},
            "players": [{"player_id": 9, "name": "A", "team_id": 1, "min_l10": 30.0,
                         "p": {m: {"pts": [20.0, 15.0, 25.0], "reb": [5.0, 2.0, 8.0], "ast": [4.0, 1.0, 7.0]} for m in models}},
                        {"player_id": 10, "name": "B", "team_id": 2, "min_l10": 20.0,
                         "p": {m: {"pts": [10.0, 5.0, 15.0], "reb": [3.0, 1.0, 5.0], "ast": [2.0, 0.0, 4.0]} for m in models}}]}


def test_stored_predictions_become_one_ledger_row_per_model_once_final():
    from pipeline import predict
    teams = pd.DataFrame({"game_id": ["g1"], "home_score": [105], "away_score": [99]})
    players = pd.DataFrame({"game_id": ["g1", "g1"], "player_id": [9, 10], "dnp": [0, 1], "min": [31.0, 0.0],
                            "pts": [22, 0], "reb": [4, 0], "ast": [6, 0]})
    rows = predict.rows_from_records([_record()], teams, players)
    assert len(rows) == 2 + 2 * 2 * 3                      # 2 game rows, then 2 models x 2 players x 3 stats
    df = ledger.to_frame(rows)
    assert set(df["origin"]) == {"live"} and set(df["model"]) == {"baseline", "mlp"}
    assert (df[df["kind"] == "game"]["actual"] == 1).all()
    a = df[(df["subject_id"] == 9) & (df["stat"] == "pts")]
    assert (a["actual"] == 22).all() and (a["low"] == 15).all() and (a["high"] == 25).all()
    assert df[df["subject_id"] == 10]["actual"].isna().all()   # DNP is stored as no actual, graded as void
    assert (df[df["subject_id"] == 10]["opp_id"] == 1).all()
    assert predict.rows_from_records([_record()], teams.iloc[0:0], players) == []   # not final yet: nothing is graded


def test_a_model_added_later_never_changes_stored_entries():
    from pipeline import predict
    stored = _record(("baseline",))
    before = json.loads(json.dumps(stored))
    fresh = _record(("baseline", "mlp"))
    fresh["game"]["baseline"]["home_win_prob"] = 0.1                  # a different baseline number must be ignored
    fresh["players"][0]["p"]["baseline"]["pts"] = [99.0, 90.0, 100.0]
    assert predict.merge_missing_models(stored, fresh) == ["mlp"]
    assert stored["game"]["baseline"] == before["game"]["baseline"]
    assert stored["players"][0]["p"]["baseline"] == before["players"][0]["p"]["baseline"]
    assert "mlp" in stored["models"] and "mlp" in stored["game"] and "mlp" in stored["players"][0]["p"]
