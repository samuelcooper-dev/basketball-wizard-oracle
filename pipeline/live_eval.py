"""Live win probability: model, and its evaluation on past games.

Model (a Brownian motion on the score margin, home minus away):
  p_home_win = Phi( margin / (sigma * sqrt(t)) + z * sqrt(t / 48) )
  t = minutes left in regulation, z = Phi^-1(pre-game home win probability), sigma = points of margin SD per sqrt(minute).
At t = 48 this is exactly the pre-game probability. As t shrinks the score margin takes over. sigma is one number,
fitted on the earlier part of the sample and scored on the later part.

Fetching follows the live data rules: serialized, at most 1 request per second, cached on disk, a hard stop on 429 or 403.
Run:  python -m pipeline.live_eval [--games 200]
"""

from __future__ import annotations

import argparse
import gzip
import json
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from statistics import NormalDist

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / ".pipeline-cache" / "live_eval"  # raw summaries, not committed
STATES = ROOT / "pipeline" / "cache" / "live_eval_states.json.gz"  # derived, committed
OUT = ROOT / "public" / "data" / "live_eval.json"
LEDGER = ROOT / "public" / "data" / "ledger" / "backfilled"
ESPN = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/summary?event={}"
UA = "basketball-wizard-oracle-live/1.0 (free non-commercial fan project)"
MIN_GAP_S = 1.0
N = NormalDist()
T_FLOOR = 0.1  # minutes. Stops the model dividing by zero in the last seconds.
P_CLIP = (0.001, 0.999)
REG_MIN = 48.0


def win_prob(margin: float, minutes_left: float, p_pre: float, sigma: float) -> float:
    """P(home wins). Reference implementation. src/lib/winprob.ts mirrors it and is checked against `golden_cases`."""
    p_pre = min(max(p_pre, 0.001), 0.999)
    t = min(max(minutes_left, T_FLOOR), REG_MIN)
    z = N.inv_cdf(p_pre)
    p = N.cdf(margin / (sigma * t**0.5) + z * (t / REG_MIN) ** 0.5)
    return min(max(p, P_CLIP[0]), P_CLIP[1])


def win_prob_vec(margin: np.ndarray, t: np.ndarray, p_pre: np.ndarray, sigma: float) -> np.ndarray:
    from scipy.stats import norm

    tt = np.clip(t, T_FLOOR, REG_MIN)
    z = norm.ppf(np.clip(p_pre, 0.001, 0.999))
    return np.clip(norm.cdf(margin / (sigma * np.sqrt(tt)) + z * np.sqrt(tt / REG_MIN)), *P_CLIP)


def golden_cases(sigma: float) -> list[dict]:
    cases = [(0, 48, 0.5), (0, 48, 0.7), (5, 30, 0.5), (-8, 12, 0.35), (10, 2, 0.6), (-1, 0.5, 0.8), (3, 24, 0.2), (0, 6, 0.9)]
    return [{"margin": m, "minutes_left": t, "p_pre": p, "p": round(win_prob(m, t, p, sigma), 6)} for m, t, p in cases]


def parse_clock(s: str) -> float:
    """'7:32' or '39.1' to seconds."""
    s = str(s)
    if ":" in s:
        m, sec = s.split(":", 1)
        return int(m) * 60 + float(sec)
    return float(s)


def elapsed_min(period: int, clock: str) -> float:
    rem = parse_clock(clock) / 60
    if period <= 4:
        return (period - 1) * 12 + (12 - rem)
    return 48 + (period - 5) * 5 + (5 - rem)


def game_states(summary: dict) -> dict | None:
    """Margin (home minus away) after k minutes played, k = 0..47, from the play list. None if unusable."""
    plays = summary.get("plays") or []
    if not plays:
        return None
    pts = []
    maxp = 1
    for p in plays:
        try:
            per = int(p["period"]["number"])
            pts.append((elapsed_min(per, p["clock"]["displayValue"]), int(p["homeScore"]) - int(p["awayScore"])))
            maxp = max(maxp, per)
        except (KeyError, ValueError, TypeError):
            continue
    if not pts:
        return None
    pts.sort(key=lambda x: x[0])  # stable: the same elapsed time keeps feed order
    last = plays[-1]
    final = int(last["homeScore"]) - int(last["awayScore"])
    margins, j, cur = [], 0, 0
    for m in range(48):
        while j < len(pts) and pts[j][0] <= m + 1e-9:
            cur = pts[j][1]
            j += 1
        margins.append(cur)
    return {"final_margin": final, "ot": maxp > 4, "margins": margins}


def load_games() -> list[dict]:
    rows = []
    for f in sorted(LEDGER.glob("*.json")):
        d = json.loads(f.read_text())
        ix = {c: i for i, c in enumerate(d["columns"])}
        for r in d["rows"]:
            if r[ix["kind"]] == "game" and r[ix["model"]] == "statistical" and r[ix["stat"]] == "win" and r[ix["actual"]] is not None:
                rows.append({"game_id": r[ix["game_id"]], "date": r[ix["date"]], "p_pre": float(r[ix["pred"]]), "home_won": int(r[ix["actual"]])})
    rows.sort(key=lambda g: (g["date"], g["game_id"]))
    return rows


class Blocked(RuntimeError):
    pass


def fetch_cached(game_id: str, log: dict) -> dict | None:
    RAW.mkdir(parents=True, exist_ok=True)
    f = RAW / f"{game_id}.json.gz"
    if f.exists():
        log["cached"] += 1
        return json.loads(gzip.decompress(f.read_bytes()))
    wait = log["last"] + MIN_GAP_S - time.monotonic()
    if wait > 0:
        time.sleep(wait)
    log["last"] = time.monotonic()
    log["requests"] += 1
    req = urllib.request.Request(ESPN.format(game_id), headers={"user-agent": UA, "accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            body = r.read()
    except urllib.error.HTTPError as e:
        log["status"][str(e.code)] = log["status"].get(str(e.code), 0) + 1
        if e.code in (429, 403):
            raise Blocked(f"HTTP {e.code} on game {game_id}; stopping, not retrying") from e
        log["failed"].append(game_id)
        return None
    except Exception as e:  # timeout, DNS
        log["status"]["error"] = log["status"].get("error", 0) + 1
        log["failed"].append(game_id)
        log["last_error"] = type(e).__name__
        return None
    log["status"]["200"] = log["status"].get("200", 0) + 1
    f.write_bytes(gzip.compress(body, 6))
    return json.loads(body)


def brier(p: np.ndarray, y: np.ndarray) -> float:
    return float(np.mean((p - y) ** 2))


def fit_sigma(states: list[dict]) -> float:
    """Single sigma by log loss on the training games, grid search. Uses every minute state."""
    m = np.array([s["margins"][k] for s in states for k in range(48)], float)
    t = np.array([48 - k for s in states for k in range(48)], float)
    pp = np.array([s["p_pre"] for s in states for _ in range(48)], float)
    y = np.array([s["home_won"] for s in states for _ in range(48)], float)
    best, best_ll = 2.0, -1e18
    for sg in np.arange(1.0, 4.0001, 0.01):
        p = win_prob_vec(m, t, pp, float(sg))
        ll = float(np.mean(y * np.log(p) + (1 - y) * np.log(1 - p)))
        if ll > best_ll:
            best, best_ll = float(sg), ll
    return round(best, 2)


def evaluate(states: list[dict], sigma: float, rng: np.random.Generator) -> dict:
    """Brier by game-time bucket on `states`, with a game-clustered bootstrap for the gap to pre-game only."""
    ng = len(states)
    M = np.array([s["margins"] for s in states], float)  # games x 48 (margin at end of minute k)
    pp = np.array([s["p_pre"] for s in states], float)
    y = np.array([s["home_won"] for s in states], float)
    t_left = np.array([48 - k for k in range(48)], float)  # state k is the margin after k minutes played
    live = np.empty((ng, 48))
    for k in range(48):
        live[:, k] = win_prob_vec(M[:, k], np.full(ng, t_left[k]), pp, sigma)
    pre = np.repeat(pp[:, None], 48, axis=1)
    nopri = np.empty((ng, 48))
    for k in range(48):
        nopri[:, k] = win_prob_vec(M[:, k], np.full(ng, t_left[k]), np.full(ng, 0.5), sigma)
    Y = np.repeat(y[:, None], 48, axis=1)

    def cols(a: np.ndarray, lo: int, hi: int) -> np.ndarray:
        return (a[:, lo:hi] - Y[:, lo:hi]) ** 2

    buckets = []
    defs = [(0, 6), (6, 12), (12, 18), (18, 24), (24, 30), (30, 36), (36, 42), (42, 48)]
    for lo, hi in defs:
        # states k in [lo, hi): margin after k minutes played
        bl, bp, bn = cols(live, lo, hi).mean(1), cols(pre, lo, hi).mean(1), cols(nopri, lo, hi).mean(1)
        boots = []
        for _ in range(2000):
            ix = rng.integers(0, ng, ng)
            boots.append(bl[ix].mean() - bp[ix].mean())
        buckets.append({
            "label": f"{lo} to {hi} min played", "elapsed_from": lo, "elapsed_to": hi,
            "brier_live": round(float(bl.mean()), 4), "brier_pregame_only": round(float(bp.mean()), 4), "brier_score_only": round(float(bn.mean()), 4),
            "live_minus_pregame": round(float(bl.mean() - bp.mean()), 4),
            "ci95": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
        })
    checkpoints = []
    for label, k in [("end of Q1 (12 min)", 12), ("halftime (24 min)", 24), ("end of Q3 (36 min)", 36), ("6 min left", 42), ("2 min left", 46)]:
        bl, bp = (live[:, k] - y) ** 2, (pre[:, k] - y) ** 2
        checkpoints.append({"label": label, "brier_live": round(float(bl.mean()), 4), "brier_pregame_only": round(float(bp.mean()), 4)})
    allb = {"brier_live": round(float(cols(live, 0, 48).mean()), 4), "brier_pregame_only": round(float(cols(pre, 0, 48).mean()), 4), "brier_score_only": round(float(cols(nopri, 0, 48).mean()), 4)}
    # reliability of the live probability over all states, 10 bins
    pl, yl = live.ravel(), Y.ravel()
    edges = np.linspace(0, 1, 11)
    rel = []
    for a, b in zip(edges[:-1], edges[1:]):
        mk = (pl >= a) & (pl < b if b < 1 else pl <= b)
        if mk.sum():
            rel.append({"bin": f"{a:.1f}-{b:.1f}", "n_states": int(mk.sum()), "mean_pred": round(float(pl[mk].mean()), 3), "home_won": round(float(yl[mk].mean()), 3)})
    return {"n_games": ng, "buckets": buckets, "checkpoints": checkpoints, "overall": allb, "reliability": rel}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--games", type=int, default=200)
    ap.add_argument("--refit", action="store_true", help="recompute from the committed states, no fetching")
    a = ap.parse_args()

    log = {"requests": 0, "cached": 0, "status": {}, "failed": [], "last": 0.0}
    t0 = time.monotonic()
    if a.refit and STATES.exists():
        states = json.loads(gzip.decompress(STATES.read_bytes()))["games"]
        sample_n, ot_n = None, None
    else:
        allg = load_games()
        idx = sorted(set(np.linspace(0, len(allg) - 1, min(a.games, len(allg))).round().astype(int).tolist()))
        sample = [allg[i] for i in idx]  # spread evenly over the whole backtest window
        states, ot_n = [], 0
        try:
            for i, g in enumerate(sample):
                s = fetch_cached(g["game_id"], log)
                if s is None:
                    continue
                st = game_states(s)
                if st is None:
                    continue
                if st["ot"]:
                    ot_n += 1
                states.append({**g, **st})
                if (i + 1) % 25 == 0:
                    print(f"{i + 1}/{len(sample)} games, {log['requests']} requests", flush=True)
        except Blocked as e:
            print("BLOCKED:", e)
            return 2
        sample_n = len(sample)
        STATES.write_bytes(gzip.compress(json.dumps({"games": states}, separators=(",", ":")).encode(), 9))
    elapsed = time.monotonic() - t0

    used = [s for s in states if not s["ot"]]
    used.sort(key=lambda s: (s["date"], s["game_id"]))
    cut = int(len(used) * 0.6)
    train, test = used[:cut], used[cut:]
    sigma = fit_sigma(train)
    rng = np.random.default_rng(7)
    res = evaluate(test, sigma, rng)
    res_train = evaluate(train, sigma, rng)["overall"]
    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "model": "Brownian motion on the score margin. p = Phi(margin / (sigma * sqrt(minutes_left)) + Phi^-1(p_pre) * sqrt(minutes_left / 48)). Not a trained neural network.",
        "sigma_per_sqrt_min": sigma,
        "sigma_fit": "one number, fitted by log loss on the earlier 60% of sampled games (by date), scored on the later 40%",
        "sample": {
            "games_requested": sample_n, "games_with_data": len(states), "overtime_games_excluded": len(states) - len(used),
            "games_used": len(used), "train_games": len(train), "test_games": len(test),
            "train_dates": [train[0]["date"], train[-1]["date"]] if train else None,
            "test_dates": [test[0]["date"], test[-1]["date"]] if test else None,
            "pregame_source": "statistical model, calibrated, walk-forward backtest rows of the ledger (origin backfilled)",
        },
        "fetch": {"requests": log["requests"], "from_disk_cache": log["cached"], "status_counts": log["status"], "failed_games": len(log["failed"]), "seconds": round(elapsed, 1), "max_rate_per_s": 1},
        "test": res, "train_overall": res_train,
        "golden": golden_cases(sigma),
        "limitations": [
            "Possession, fouls, the shot clock, who is on the floor and injuries are not modelled. The model sees only the score margin, the time left and the pre-game probability.",
            "sigma is one league-wide number from a few months of one season. Pace and variance differ by team and by game.",
            "Overtime games are excluded from the evaluation, so the numbers say nothing about games that go to overtime.",
            "Scored on about 40% of the sample, which is a few dozen games, so the later buckets have wide intervals. The 95% intervals resample whole games.",
            "Pre-game probabilities are the ledger's backtest rows, not live-locked predictions.",
        ],
    }
    OUT.write_text(json.dumps(out, indent=1))
    print(json.dumps({k: out[k] for k in ("sigma_per_sqrt_min", "sample", "fetch")}, indent=1))
    print("overall test", res["overall"], "train", res_train)
    for b in res["buckets"]:
        print(b)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
