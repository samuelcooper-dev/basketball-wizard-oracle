"""Phase 1.6: injury log, point-in-time lookups, injury features, and DNP voiding."""

import pandas as pd
import pytest

from pipeline import aggregates, design, ingest, injuries, injury_hist, ledger, predict
from pipeline.design import game_features, minutes_features, player_features

CFG = {
    "interval_level": 0.8,
    "stats": {
        "pts": {"headline": "interval", "secondary": "percent", "percent": {"pct": 0.20, "floor": 2}},
        "reb": {"headline": "interval", "secondary": "percent", "percent": {"pct": 0.25, "floor": 2}},
        "ast": {"headline": "percent", "secondary": "interval", "percent": {"pct": 0.25, "floor": 2}},
    },
}
CUT = "2026-12-01"


# ------------------------------------------------------------------ injury log and point-in-time lookup

def _log(rows):
    return pd.DataFrame(rows, columns=injuries.LOG_COLS)


def test_normalize_keeps_ids_and_status_and_drops_everything_else():
    raw = {"injuries": [{"id": "5", "injuries": [
        {"status": "Out", "shortComment": "gossip text", "longComment": "more text", "details": {"detail": "knee"},
         "athlete": {"id": "77", "team": {"id": "5"}}},
        {"status": "Day-To-Day", "athlete": {"id": "78", "team": {"id": "5"}}},
        {"status": "weird", "athlete": {"id": "79"}}]}]}
    rows = injuries.normalize(raw, "2026-12-01T10:00:00Z")
    assert rows == [
        {"fetched_at": "2026-12-01T10:00:00Z", "player_id": 77, "team_id": 5, "status": "out", "source": "espn"},
        {"fetched_at": "2026-12-01T10:00:00Z", "player_id": 78, "team_id": 5, "status": "day-to-day", "source": "espn"}]
    assert set(rows[0]) == set(injuries.LOG_COLS)   # no free text survives


def test_unchanged_report_adds_a_snapshot_line_but_no_log_rows(tmp_path):
    lp, sp = tmp_path / "log.csv.gz", tmp_path / "snap.csv"
    r = [{"fetched_at": "t1", "player_id": 1, "team_id": 9, "status": "out", "source": "espn"}]
    assert injuries.record_snapshot(r, "t1", log_path=lp, snap_path=sp)["changed"] == 1
    r2 = [{**r[0], "fetched_at": "t2"}]
    assert injuries.record_snapshot(r2, "t2", log_path=lp, snap_path=sp)["changed"] == 0
    assert len(injuries.load_log(lp)) == 1 and len(injuries.load_snapshots(sp)) == 2
    # the player leaves the report: an explicit "available" row is logged so the lookup can see it
    assert injuries.record_snapshot([], "t3", log_path=lp, snap_path=sp)["changed"] == 1
    assert injuries.state_at(injuries.load_log(lp), "t3").empty
    assert len(injuries.state_at(injuries.load_log(lp), "t2")) == 1


def test_lookup_never_reads_a_row_fetched_after_the_lock():
    log = _log([("2026-12-01T10:00:00Z", 1, 9, "questionable", "espn"),
                ("2026-12-01T22:00:00Z", 1, 9, "out", "espn"),
                ("2026-12-01T22:00:00Z", 2, 9, "out", "espn")])
    snaps = pd.DataFrame({"fetched_at": ["2026-12-01T10:00:00Z", "2026-12-01T22:00:00Z"], "source": "espn",
                          "n_listed": 1, "n_changed": 1})
    games = pd.DataFrame({"game_id": ["g"], "tipoff_utc": ["2026-12-02T00:00Z"], "home_id": [9], "away_id": [3]})
    st = injuries.game_states(log, snaps, games)    # tipoff 00:00Z minus 90 min: lock 22:30Z, the 22:00 rows count
    assert sorted(st["player_id"]) == [1, 2] and set(st["status"]) == {"out"}
    games2 = games.assign(tipoff_utc="2026-12-01T23:00Z")   # lock 21:30Z: the 22:00 rows are in the future
    st2 = injuries.game_states(log, snaps, games2)
    assert list(st2["status"]) == ["questionable"] and list(st2["player_id"]) == [1]
    up = [{"id": "g", "home": {"id": 9}, "away": {"id": 3}}]
    live = injuries.live_states(log, snaps, up, "2026-12-01T21:30:00Z")
    assert list(live["status"]) == ["questionable"]


def test_a_game_with_no_snapshot_before_its_lock_has_no_state():
    log = _log([("2026-12-01T23:00:00Z", 1, 9, "out", "espn")])
    snaps = pd.DataFrame({"fetched_at": ["2026-12-01T23:00:00Z"], "source": "espn", "n_listed": 1, "n_changed": 1})
    games = pd.DataFrame({"game_id": ["g"], "tipoff_utc": ["2026-12-02T00:00Z"], "home_id": [9], "away_id": [3]})
    assert injuries.game_states(log, snaps, games).empty    # lock 22:30Z, nothing had been logged yet


def test_sources_are_never_blended_inside_one_game_team():
    games = pd.DataFrame({"game_id": ["g"], "tipoff_utc": ["2026-12-02T00:00Z"], "home_id": [9], "away_id": [3]})
    hist = pd.DataFrame({"game_id": ["g"], "player_id": [1], "team_id": [9], "status": ["out"], "asof": ["x"]})
    hist_games = pd.DataFrame({"game_id": ["g"], "team_id": [9], "asof": ["x"], "n_listed": [1]})
    log = _log([("2026-12-01T10:00:00Z", 1, 9, "day-to-day", "espn"), ("2026-12-01T10:00:00Z", 5, 9, "out", "espn"),
                ("2026-12-01T10:00:00Z", 6, 3, "out", "espn")])
    snaps = pd.DataFrame({"fetched_at": ["2026-12-01T10:00:00Z"], "source": "espn", "n_listed": 3, "n_changed": 3})
    out = injury_hist.combined_states(games, log, snaps, hist, hist_games)
    home = out[out["team_id"] == 9]
    assert list(home["player_id"]) == [1] and list(home["status"]) == ["out"]    # the report wins for team 9
    away = out[out["team_id"] == 3]
    assert list(away["player_id"]) == [6]                                        # no report for team 3: ESPN log


# ------------------------------------------------------------------ historical report reduction

def test_history_build_takes_the_last_report_at_or_before_the_lock():
    # three teams in three matchups so every team's abbreviation is unambiguous
    cols = ["report_datetime", "game_date", "away_team_abbr", "home_team_abbr", "team", "report_player_name",
            "current_status", "reason", "team_id"]
    raw = pd.DataFrame([
        # tipoff 2026-12-02T00:00Z = 19:00 ET on Dec 1, lock 17:30 ET
        ("2026-12-01 16:00:00", "2026-12-01", "AAA", "BBB", "Team A", "Doe, John", "Questionable", "x", 1),
        ("2026-12-01 17:15:00", "2026-12-01", "AAA", "BBB", "Team A", "Doe, John", "Out", "x", 1),
        ("2026-12-01 18:00:00", "2026-12-01", "AAA", "BBB", "Team A", "Doe, John", "Available", "x", 1),   # after lock
        ("2026-12-01 17:15:00", "2026-12-01", "AAA", "BBB", "Team B", "Roe, Rich", "Out", "x", 2),
        ("2026-12-01 17:15:00", "2026-12-01", "AAA", "CCC", "Team A", "Doe, John", "Out", "x", 1),
        ("2026-12-01 17:15:00", "2026-12-01", "AAA", "CCC", "Team C", "Poe, Pat", "Out", "x", 3),
        ("2026-12-01 17:15:00", "2026-12-01", "BBB", "CCC", "Team B", "Roe, Rich", "Out", "x", 2),
        ("2026-12-01 17:15:00", "2026-12-01", "BBB", "CCC", "Team C", "Poe, Pat", "Out", "x", 3),
    ], columns=cols)
    tg = pd.DataFrame({"game_id": ["g1", "g2", "g3"], "date": ["2026-12-01"] * 3,
                       "tipoff_utc": ["2026-12-02T00:00Z"] * 3, "home_id": [12, 13, 13], "away_id": [11, 11, 12],
                       "home_abbr": ["BBB", "CCC", "CCC"], "away_abbr": ["AAA", "AAA", "BBB"]})
    pg = pd.DataFrame({"player_id": [101, 102, 103], "team_id": [11, 12, 13],
                       "name": ["John Doe", "Rich Roe", "Pat Poe"]})
    rows, games, diag = injury_hist.build(raw, tg, pg)
    g1 = rows[(rows["game_id"] == "g1") & (rows["team_id"] == 11)]
    assert list(g1["status"]) == ["out"]                 # the 17:15 version, not the 16:00 one and not the 18:00 one
    assert (rows["asof"] <= "2026-12-01T22:30:00Z").all()   # nothing after the lock is ever stored
    assert diag["reports_after_tipoff_share"] == 0.0


def test_history_name_matching_flips_and_strips_suffixes():
    assert injury_hist.flip_name("Trent Jr., Gary") == "gary trent"
    assert injury_hist.norm_name("Jaren Jackson Jr.") == "jaren jackson"
    assert injury_hist.flip_name("Dort, Luguentz") == "luguentz dort"


# ------------------------------------------------------------------ injury features

def _long_and_players():
    long = pd.DataFrame({"game_id": ["a", "b", "c"], "team_id": [1, 1, 1], "order": [1, 2, 3]})
    players = pd.DataFrame({"team_id": [1] * 6, "order": [1, 1, 2, 2, 3, 3], "player_id": [10, 11, 10, 11, 10, 11],
                            "min": [30.0, 10.0, 30.0, 10.0, 30.0, 10.0]})
    return long, players


def test_out_share_is_the_recent_minutes_of_teammates_listed_out():
    long, players = _long_and_players()
    inj = pd.DataFrame({"game_id": ["c"], "player_id": [10], "team_id": [1], "code": [4]})
    s = design.team_out_share(players, long, inj).set_index("game_id")["out_share"]
    assert s["c"] == pytest.approx(60 / 80)            # player 10 held 60 of 80 minutes in games a and b
    assert s["a"] == 0.0 and s["b"] == 0.0             # no one listed
    assert design.team_out_share(players, long, inj.assign(code=2))["out_share"].eq(0.0).all()   # questionable is not Out
    assert design.team_out_share(players, long, None)["out_share"].eq(0.0).all()


def test_out_share_uses_only_minutes_from_before_the_game():
    long, players = _long_and_players()
    inj = pd.DataFrame({"game_id": ["b"], "player_id": [10], "team_id": [1], "code": [4]})
    base = design.team_out_share(players, long, inj).set_index("game_id")["out_share"]["b"]
    assert base == pytest.approx(30 / 40)
    poisoned = players.copy()
    poisoned.loc[poisoned["order"] >= 2, "min"] = 999.0   # game b itself and everything after
    assert design.team_out_share(poisoned, long, inj).set_index("game_id")["out_share"]["b"] == pytest.approx(base)


def test_injury_flag_off_gives_back_the_original_feature_sets():
    assert game_features(False) == design.GAME_FEATURES
    assert player_features(False) == design.PLAYER_FEATURES
    assert minutes_features(False) == design.MINUTES_FEATURES
    assert set(game_features(True)) - set(design.GAME_FEATURES) == set(design.GAME_INJURY)
    assert set(player_features(True)) - set(design.PLAYER_FEATURES) == set(design.PLAYER_INJURY)
    assert set(minutes_features(True)) - set(design.MINUTES_FEATURES) == set(design.PLAYER_INJURY)


def test_both_learned_models_get_the_same_injury_features():
    from pipeline import models as M
    for flag in (True, False):
        s, m = M.make("statistical", injury=flag), M.make("mlp", injury=flag)
        assert s.GF == m.GF == game_features(flag)
        assert s.PF == m.PF == player_features(flag)


@pytest.fixture(scope="module")
def cache():
    return ingest.load_cache()


def _inj(cache):
    teams, _ = cache
    hist = injury_hist.hist_game_states(injury_hist.load_hist())
    return hist[hist["game_id"].isin(set(teams["game_id"]))].reset_index(drop=True)


def test_injury_features_for_past_rows_ignore_the_future(cache):
    """Rows dated on or before CUT keep identical features when everything after CUT is corrupted, including the
    injury state of later games."""
    teams, players = cache
    inj = _inj(cache)
    a = predict.build_frames(teams, players, inj=inj)
    t, p = teams.copy(), players.copy()
    t.loc[t["date"] > CUT, ["home_score", "away_score"]] = [150.0, 3.0]
    late = p["date"] > CUT
    for c in ("pts", "reb", "ast", "min", "stl", "blk", "tov"):
        p.loc[late, c] = p.loc[late, c] * 1000 + 777
    date_of = dict(zip(teams["game_id"], teams["date"]))
    bad = inj.copy()
    bad.loc[bad["game_id"].map(date_of) > CUT, ["status", "code"]] = ["out", 4]
    b = predict.build_frames(t, p, inj=bad)
    assert (a.gd["out_share_home"] > 0).any() and (a.el["inj_code"] > 0).any()    # the test is not vacuous
    for name, x, y, cols in (("games", a.gd, b.gd, game_features(True)), ("players", a.el, b.el, player_features(True))):
        key = "game_id" if name == "games" else ["game_id", "player_id"]
        x = x[x["date"] <= CUT].set_index(key).sort_index()
        y = y[y["date"] <= CUT].set_index(key).sort_index()
        assert len(x) > 100
        pd.testing.assert_frame_equal(x[cols], y[cols], check_exact=False, rtol=1e-9)


def test_player_own_status_comes_from_the_lock_state_of_that_game(cache):
    teams, players = cache
    f = predict.build_frames(teams, players, inj=_inj(cache))
    flagged = f.el[f.el["inj_code"] > 0]
    assert len(flagged) > 50 and flagged["inj_status"].notna().all()
    assert (flagged["inj_code"] == flagged["inj_status"].map(injuries.code)).all()
    none = predict.build_frames(teams, players)
    assert (none.el["inj_code"] == 0).all() and (none.gd["out_share_home"] == 0).all()


# ------------------------------------------------------------------ DNP voiding

def _p(pid, actual, stat="pts", model="baseline", gid="g1", status=None):
    return ledger.player_row("2026-12-01", gid, 1, 2, pid, stat, model, "v", 20.0, 15.0, 25.0, actual, "live", "t",
                             status=status)


def test_player_status_zero_minutes_is_dnp_and_limited_minutes_is_played():
    assert ledger.player_status(0.0, None) == "dnp"
    assert ledger.player_status(None, None) == "dnp"
    assert ledger.player_status(0.0, 0.0) == "dnp"
    assert ledger.player_status(2.0, 0.0) == "played"      # played 2 minutes and scored nothing: still graded
    assert ledger.player_status(31.0, 22.0) == "played"


def test_a_dnp_row_cannot_carry_an_actual():
    with pytest.raises(ValueError):
        _p(9, 12.0, status="dnp")
    assert _p(9, None)[ledger.IDX["status"]] == "dnp"
    assert _p(9, 12.0)[ledger.IDX["status"]] == "played"


def test_dnp_is_counted_separately_and_excluded_from_every_record_and_error():
    rows = [_p(9, 24.0), _p(10, 12.0), _p(11, None), _p(12, None),
            _p(9, 4.0, "reb"), _p(11, None, "reb"), _p(12, None, "reb")]
    acc = aggregates.accuracy(rows, CFG)["models"]["baseline"]
    assert acc["dnp_player_games"] == 2                    # players 11 and 12, counted once each across stats
    pts = acc["players"]["pts"]
    assert (pts["headline"]["wins"], pts["headline"]["losses"], pts["headline"]["voids"]) == (1, 1, 0)
    assert pts["mae"] == pytest.approx((4 + 8) / 2)
    assert pts["coverage"] == 0.5


def test_a_limited_minutes_player_is_graded_not_voided():
    rows = [_p(9, 2.0), _p(10, 0.0, status="played")]      # 0 points is a real line when minutes were played
    acc = aggregates.accuracy(rows, CFG)["models"]["baseline"]
    assert acc["dnp_player_games"] == 0
    assert acc["players"]["pts"]["headline"]["losses"] == 2


def test_dnp_in_versus_counts_only_lines_every_model_voided():
    rows = []
    for m in ("baseline", "mlp"):
        rows += [_p(9, 24.0, model=m), _p(10, None, model=m),
                 ledger.game_row("2026-12-01", "g1", 1, 2, m, "v", 0.6, 3.0, 100, 90, "live", "t")]
    rows.append(_p(11, None, model="baseline"))            # only one model has this one, so it is not a common void
    v = aggregates.versus(rows, 100, 14)
    assert v["n_dnp_player_games"] == 1
    assert v["n_player_lines"] == 1


def test_schema_2_player_rows_without_an_actual_count_as_dnp():
    old = _p(9, None)[:17] + [None] * 4                    # what a padded schema 2 row looks like
    assert aggregates.dnp_keys([old])["baseline"] == {"g1|9"}


def test_stored_predictions_turn_zero_minute_players_into_dnp_rows():
    teams = pd.DataFrame({"game_id": ["g1"], "home_score": [105], "away_score": [99]})
    players = pd.DataFrame({"game_id": ["g1", "g1", "g1"], "player_id": [9, 10, 11], "dnp": [0, 0, 0],
                            "min": [31.0, 0.0, 3.0], "pts": [22, 0, 0], "reb": [4, 0, 1], "ast": [6, 0, 0]})
    meta = {"baseline": {"game_version": "b_g", "player_version": "b_p", "made_at": "2026-12-01T09:00:00+00:00"}}
    rec = {"game_id": "g1", "date": "2026-12-01", "home": {"id": 1}, "away": {"id": 2}, "models": meta,
           "game": {"baseline": {"home_win_prob": 0.6, "pred_margin": 2.0}}, "lock_at": "2026-12-01T22:31:00Z",
           "inj_out_share": {"home": 0.25, "away": 0.0},
           "players": [{"player_id": pid, "name": "x", "team_id": 1, "min_l10": 20.0, "inj": inj,
                        "p": {"baseline": {s: [10.0, 5.0, 15.0] for s in ("pts", "reb", "ast")}}}
                       for pid, inj in ((9, None), (10, "day-to-day"), (11, None), (12, "out"))]}
    df = ledger.to_frame(predict.rows_from_records([rec], teams, players))
    pl = df[(df["kind"] == "player") & (df["stat"] == "pts")].set_index("subject_id")
    assert pl.loc[9, "status"] == "played" and pl.loc[9, "actual"] == 22
    assert pl.loc[10, "status"] == "dnp" and pd.isna(pl.loc[10, "actual"])       # in the box score with 0 minutes
    assert pl.loc[11, "status"] == "played" and pl.loc[11, "actual"] == 0         # 3 minutes: limited, not void
    assert pl.loc[12, "status"] == "dnp" and pd.isna(pl.loc[12, "actual"])       # not in the box score at all
    assert pl.loc[10, "inj_status"] == "day-to-day" and pd.isna(pl.loc[9, "inj_status"])
    assert (df["lock_at"] == "2026-12-01T22:31:00Z").all()
    assert pl.loc[9, "inj_out_share"] == 0.25


# ------------------------------------------------------------------ lock runs

def test_a_check_that_finds_nothing_new_writes_nothing(tmp_path):
    lp, sp = tmp_path / "log.csv.gz", tmp_path / "snap.csv"
    r = [{"fetched_at": "t1", "player_id": 1, "team_id": 9, "status": "out", "source": "espn"}]
    injuries.record_snapshot(r, "t1", log_path=lp, snap_path=sp, skip_unchanged=True)
    assert len(injuries.load_snapshots(sp)) == 1                         # the first look changed the log, so it is kept
    out = injuries.record_snapshot([{**r[0], "fetched_at": "t2"}], "t2", log_path=lp, snap_path=sp, skip_unchanged=True)
    assert out["written"] is False and len(injuries.load_snapshots(sp)) == 1
    injuries.record_snapshot([{**r[0], "fetched_at": "t3"}], "t3", log_path=lp, snap_path=sp)   # a lock run always records
    assert len(injuries.load_snapshots(sp)) == 2


def _game(gid, tip, state="pre", season_type=2):
    return {"id": gid, "tipoff_utc": tip, "state": state, "season_type": season_type}


def test_lock_window_picks_games_between_15_and_125_minutes_out_and_never_relocks():
    from datetime import datetime, timezone
    from pipeline import run
    from pipeline import models as M
    now = datetime(2026, 12, 17, 22, 0, tzinfo=timezone.utc)
    games = [_game("soon", "2026-12-17T23:30Z"),        # 90 min
             _game("edge", "2026-12-18T00:05Z"),        # 125 min
             _game("far", "2026-12-18T00:30Z"),         # 150 min
             _game("almost", "2026-12-17T22:10Z"),      # 10 min: too late to lock honestly
             _game("started", "2026-12-17T21:00Z", state="in"),
             _game("preseason", "2026-12-17T23:30Z", season_type=1),
             _game("done", "2026-12-17T23:30Z"), _game("partial", "2026-12-17T23:45Z")]
    have = {"done": {"models": {n: {} for n in M.MODEL_IDS}}, "partial": {"models": {M.BASELINE: {}}}}
    due = [g["id"] for g in run.lock_due(games, have, now)]
    assert due == ["soon", "edge", "partial"]            # a stored game missing a model is still due, a complete one is not


def test_storing_a_lock_never_replaces_a_stored_prediction(tmp_path, monkeypatch):
    from pipeline import run
    monkeypatch.setattr(run, "PRED_DIR", tmp_path)
    old = {"game_id": "g1", "date": "2026-12-17", "models": {"baseline": {}}, "game": {"baseline": {"home_win_prob": 0.6}},
           "players": [], "lock_at": None}
    new = {"game_id": "g1", "date": "2026-12-17", "models": {"baseline": {}, "mlp": {}},
           "game": {"baseline": {"home_win_prob": 0.1}, "mlp": {"home_win_prob": 0.7}}, "players": [], "lock_at": "later"}
    stored = {"2026-12-17": [old]}
    made, added = run.store_fresh(stored, {"g1": old}, [new])
    assert (made, added) == (0, 1)
    assert old["game"]["baseline"]["home_win_prob"] == 0.6 and old["lock_at"] is None and "mlp" in old["game"]


def test_limitations_numbers_come_from_the_aggregates():
    from pipeline import limitations
    ver = {"min_graded_for_claim": 123,
           "backfilled": {"n_games": 77, "n_player_lines": 3000, "n_dnp_player_games": 9, "from": "2026-10-20", "to": "2026-11-01"},
           "live": {"n_games": 4, "n_player_lines": 120, "n_dnp_player_games": 2}}
    out = limitations.build(ver)
    assert out["size"]["backtest_games"] == 77 and out["size"]["backtest_player_lines_per_stat"] == 1000
    assert out["size"]["dnp_player_games_voided_live"] == 2
    text = " ".join(i["text"] for i in out["items"])
    assert "77 " in text and "123" in text and "1000 player lines" in text
    ids = {i["id"] for i in out["items"]}
    assert {"no_lineups", "after_lock", "blowouts", "unofficial_data", "within_noise", "backfilled", "dnp", "not_advice"} <= ids


def test_limitations_survive_empty_aggregates():
    from pipeline import limitations
    out = limitations.build({})
    assert out["size"]["backtest_games"] == 0 and len(out["items"]) >= 8
