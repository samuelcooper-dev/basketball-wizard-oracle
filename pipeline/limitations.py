"""public/data/limitations.json: what the Oracle cannot know and how far its numbers can be trusted.

The wording is fixed here. Every number in it (backtest size, voided DNP lines, the claim threshold) is read from the
ledger aggregates passed in, never typed.
"""
from __future__ import annotations

from typing import Any

from .features import STATS


def build(versus: dict[str, Any]) -> dict[str, Any]:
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
        {"id": "injury_scale", "title": "Backtest and live injury data differ",
         "text": "The backtest uses the official report history with five statuses. Live lock runs use ESPN's feed, which has a "
                 "coarser scale. The injury features were measured on the first kind and used on the second."},
        {"id": "within_noise", "title": "Small gaps are noise",
         "text": f"A difference smaller than twice its paired standard error is labeled 'within noise'. No model is named the leader "
                 f"under {min_n} graded predictions. With {games} backtest games, most game-level gaps between the models "
                 f"are within noise. Standard errors on player lines treat each line as independent, but lines from the same "
                 f"game are correlated, so those standard errors are probably too small and player gaps look firmer than they are."},
        {"id": "backfilled", "title": "Backfilled results are not the live record",
         "text": f"The backtest ({games} games, {per_stat} player lines per stat, {bf.get('from')} to {bf.get('to')}) is a walk-forward "
                 f"replay with a nominal lock of 90 minutes before tipoff. It is kept apart from the live record, which counts only "
                 f"predictions frozen before tipoff with a stored lock time."},
        {"id": "dnp", "title": "DNP predictions are voided",
         "text": f"When a player does not play, the prediction is voided, not scored as a miss, and counted separately "
                 f"({dnp_bf} player-games in the backtest, {dnp_live} live). This keeps records and error metrics about players who "
                 f"played, and it also means the Oracle is never penalized for a scratch it could not see."},
        {"id": "not_advice", "title": "Not betting advice, not affiliated",
         "text": "These are statistical predictions for entertainment and analysis. They are not betting advice. This project is not "
                 "affiliated with, endorsed by, or sponsored by the NBA or ESPN."},
    ]
    return {"size": size, "items": items}
