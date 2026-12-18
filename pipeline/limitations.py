"""public/data/limitations.json: what the Oracle cannot know and how far its numbers can be trusted.

The wording is fixed here. Every number in it (backtest size, voided DNP lines, the claim threshold) is read from the
ledger aggregates passed in, never typed.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .features import STATS


def _noise_tail(ab: dict[str, Any] | None) -> str:
    base = ("Standard errors in the model comparison treat each player line as independent, but lines from the same game are "
            "correlated, so they are probably somewhat too small.")
    if not ab:
        return base
    ratios = [d["boot_se"] / d["naive_se"] for m in ab["models"].values() for d in m["players"].values() if d.get("naive_se")]
    ratios = [r for r in ratios if r > 0]
    if not ratios:
        return base
    return (base + f" In the injury ablation a game-clustered bootstrap gave player-line standard errors {min(ratios):.2f} to "
            f"{max(ratios):.2f} times the independent ones, so the effect is real but the intervals are a bit wider. "
            f"The ablation labels use the bootstrap.")


def _live_items() -> list[dict[str, Any]]:
    f = Path(__file__).resolve().parent.parent / "public" / "data" / "live_eval.json"
    try:
        ev = json.loads(f.read_text())
        o, n = ev["test"]["overall"], ev["sample"]["test_games"]
    except (OSError, KeyError, ValueError):
        return []
    return [
        {"id": "live_winprob", "title": "Live win probability is lightly tested",
         "text": f"It uses only the score margin, the time left and the pre-game probability. It was scored on {n} past games it was not fitted on "
                 f"(mean Brier {o['brier_live']:.3f} against {o['brier_pregame_only']:.3f} for the pre-game number alone and "
                 f"{o['brier_score_only']:.3f} with no pre-game prior, so the prior did not help on that sample). Overtime games were excluded, "
                 f"and possession, fouls and lineups are not modelled."},
        {"id": "live_projection", "title": "Live player projections are a heuristic",
         "text": "The pace shown for each player blends the pre-game line with their rate so far. It is a rule of thumb, not a trained model, and it has "
                 "not been evaluated. Minutes use the last-10 average because the stored pre-game record has no minutes forecast."},
        {"id": "rolling_windows", "title": "Rolling bands overlap and the sample is short",
         "text": "Rolling comparisons use overlapping windows of game dates, so neighbouring points are not independent and a run of clear windows is one "
                 "finding seen many times. Bands resample whole games, which handles correlation inside a game but not across a team's nights. "
                 "Windows under 20 games are not drawn. The learning curve uses one fixed test set, and its player standard errors treat lines as independent."},
        {"id": "live_feed", "title": "The live feed is unofficial and can lag or stop",
         "text": "Live scores and plays come from ESPN's unofficial feed through a rate limited relay (one upstream request per second at most, a game "
                 "no more than every 15 seconds). The page says when the data is stale. The delay from a play to the screen has not yet been measured "
                 "on a real live game."},
    ]


def _calibration_item(cal: dict[str, Any] | None) -> list[dict[str, Any]]:
    st = ((cal or {}).get("models") or {}).get("statistical")
    if not st:
        return []

    def pooled(k: str) -> dict[str, Any]:
        return next(r for r in st[k]["reliability"] if r.get("pooled"))

    raw, fit = pooled("raw"), pooled("platt")
    return [{"id": "calibration", "title": "Win probabilities are still overconfident at 70 to 90 percent",
             "text": f"Game probabilities are Platt scaled, fitted walk-forward on earlier games only. In the backtest the statistical "
                     f"model's picks at 70 to 90 percent confidence won {raw['hit_rate'] * 100:.1f}% of {raw['n']} games before scaling "
                     f"and {fit['hit_rate'] * 100:.1f}% of {fit['n']} after, against about {fit['mean_conf'] * 100:.0f}% claimed. "
                     f"Scaling helped a little but did not fix it. The cause is unknown (a new-season shift or small samples are both possible)."}]


def build(versus: dict[str, Any], calibration: dict[str, Any] | None = None, ablation: dict[str, Any] | None = None) -> dict[str, Any]:
    bf, live = versus.get("backfilled") or {}, versus.get("live") or {}
    min_n = versus.get("min_graded_for_claim")
    games, lines = bf.get("n_games", 0), bf.get("n_player_lines", 0)
    per_stat = lines // len(STATS) if STATS else 0
    dnp_bf, dnp_live = bf.get("n_dnp_player_games", 0), live.get("n_dnp_player_games", 0)
    size = {"backtest_games": games, "backtest_player_lines_per_stat": per_stat, "backtest_from": bf.get("from"),
            "backtest_to": bf.get("to"), "live_games": live.get("n_games", 0), "live_player_lines": live.get("n_player_lines", 0),
            "min_graded_for_claim": min_n, "dnp_player_games_voided_backtest": dnp_bf, "dnp_player_games_voided_live": dnp_live}
    items = [
        {"id": "no_lineups", "title": "No confirmed lineups or projected minutes",
         "text": "Starting lineups and minute plans are not public before tipoff from a free source. The models infer minutes from "
                 "recent games and the injury report. Injury and rest statuses can be late, wrong, or missing."},
        {"id": "after_lock", "title": "Anything after the lock is invisible",
         "text": "Predictions are frozen about 90 to 120 minutes before tipoff. Late scratches, rest decisions announced after the "
                 "lock, and injuries during a game are not seen. A scratched player's line is voided as a DNP, but a player who "
                 "leaves early and plays limited minutes is still graded."},
        {"id": "blowouts", "title": "Blowouts shorten minutes",
         "text": "Starters sit in lopsided games. The minutes model does not use the predicted margin or any game script. It works "
                 "from each player's recent minutes, rest and injury context, so minute cuts in a blowout are not anticipated "
                 "and show up as error in points, rebounds and assists."},
        {"id": "unofficial_data", "title": "Unofficial free data",
         "text": "Scores, box scores, schedules and live injury status come from ESPN's unofficial public endpoints, which can change "
                 "or stop without notice. Historical injury reports come from a community compilation of the official NBA report. "
                 "Every page shows when it was last updated, and a missed fetch leaves gaps instead of invented values."},
        {"id": "injury_scale", "title": "Injury inputs are coarse and from two sources",
         "text": "Live lock runs use ESPN's feed, which has two statuses (Out and Day-To-Day). The backtest uses the official report "
                 "history, whose five statuses are collapsed onto those two so both see the same input. The sources can still "
                 "disagree on who is listed and when, so live performance may differ from the backtest."},
        {"id": "within_noise", "title": "Small gaps are noise",
         "text": f"A difference smaller than twice its paired standard error is labeled 'within noise'. No model is named the leader "
                 f"under {min_n} graded predictions. With {games} backtest games, most game-level gaps between the models "
                 f"are within noise. {_noise_tail(ablation)}"},
        {"id": "backfilled", "title": "Backfilled results are not the live record",
         "text": f"The backtest ({games} games, {per_stat} player lines per stat, {bf.get('from')} to {bf.get('to')}) is a walk-forward "
                 f"replay with a nominal lock of 90 minutes before tipoff. It is kept apart from the live record, which counts only "
                 f"predictions frozen before tipoff with a stored lock time."},
        {"id": "dnp", "title": "DNP predictions are voided",
         "text": f"When a player does not play, the prediction is voided, not scored as a miss, and counted separately "
                 f"({dnp_bf} player-games in the backtest, {dnp_live} live). This keeps records and error metrics about players who "
                 f"played, and it also means the Oracle is never penalized for a scratch it could not see."},
        *_calibration_item(calibration),
        *_live_items(),
        {"id": "not_advice", "title": "Not betting advice, not affiliated",
         "text": "These are statistical predictions for entertainment and analysis. They are not betting advice. This project is not "
                 "affiliated with, endorsed by, or sponsored by the NBA or ESPN."},
    ]
    return {"size": size, "items": items}
