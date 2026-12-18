"""Probe the live Worker like a viewer would, never faster than every 15 seconds.

Calls /api/probe on a fixed schedule (no catch-up bursts), logs HTTP status, client latency and staleness,
and writes a CSV plus a markdown summary. It talks to our Worker only. The Worker is what talks to ESPN, under its own limits.
Usage: python scripts/live_probe.py --url https://... --minutes 5 [--interval 15] [--out probe.csv] [--game ID]
"""
import argparse, csv, json, os, statistics, sys, time, urllib.error, urllib.request

MIN_INTERVAL = 15


def get(url: str, timeout: float = 10.0):
    t0 = time.perf_counter()
    req = urllib.request.Request(url, headers={"user-agent": "bwo-live-probe/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            code = r.status
    except urllib.error.HTTPError as e:
        body, code = e.read(), e.code
    except Exception:
        return 0, None, (time.perf_counter() - t0) * 1000
    ms = (time.perf_counter() - t0) * 1000
    try:
        return code, json.loads(body), ms
    except Exception:
        return code, None, ms


def pct(sorted_vals, q):
    if not sorted_vals:
        return None
    return sorted_vals[min(len(sorted_vals) - 1, int(round(q * (len(sorted_vals) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--minutes", type=float, default=5)
    ap.add_argument("--interval", type=float, default=15)
    ap.add_argument("--game", default="")
    ap.add_argument("--out", default="probe.csv")
    a = ap.parse_args()
    interval = max(a.interval, MIN_INTERVAL)
    base = a.url.rstrip("/")
    n_target = max(1, int(a.minutes * 60 // interval))

    _, st0, _ = get(f"{base}/api/status")
    rows = []
    start = time.monotonic()
    for i in range(n_target):
        due = start + i * interval
        wait = due - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        q = f"?game={a.game}" if a.game else ""
        code, body, ms = get(f"{base}/api/probe{q}")
        b = body or {}
        rows.append({
            "t": time.strftime("%H:%M:%S", time.gmtime()), "http": code, "client_ms": round(ms), "server_ms": b.get("server_ms"),
            "ok": b.get("ok"), "board_stale": b.get("board_stale"), "board_age_s": b.get("board_age_s"), "board_from": b.get("board_from"),
            "live_games": b.get("live_games"), "game_id": b.get("game_id"), "game_state": b.get("game_state"),
            "game_stale": b.get("game_stale"), "game_age_s": b.get("game_age_s"), "newest_play_lag_s": b.get("newest_play_lag_s"),
            "backoff_s": b.get("backoff_s"),
        })
        print(rows[-1], flush=True)
    _, st1, _ = get(f"{base}/api/status")

    with open(a.out, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    n = len(rows)
    ok200 = sum(1 for r in rows if r["http"] == 200)
    fresh = sum(1 for r in rows if r["http"] == 200 and r["ok"] and not r["board_stale"] and not r["game_stale"])
    lat = sorted(r["client_ms"] for r in rows)
    live = [r for r in rows if (r["live_games"] or 0) > 0]
    lags = sorted(r["newest_play_lag_s"] for r in rows if r["newest_play_lag_s"] is not None)
    up = None
    if st0 and st1:
        up = st1["totals"]["up"] - st0["totals"]["up"]
    out = []
    out.append(f"## Live probe: {n} samples over {a.minutes:g} min, every {interval:g} s")
    out.append("")
    out.append(f"- HTTP 200: **{ok200}/{n} ({100*ok200/n:.1f}%)**")
    out.append(f"- 200 with fresh data (board and game not stale): {fresh}/{n} ({100*fresh/n:.1f}%)")
    out.append(f"- Client latency ms: p50 {pct(lat,.5)}, p95 {pct(lat,.95)}, max {lat[-1]}")
    out.append(f"- Samples with a live game on the board: {len(live)}/{n}")
    if lags:
        out.append(f"- Newest play lag at the Worker (s, ESPN wall clock to Worker holding it): p50 {pct(lags,.5)}, p95 {pct(lags,.95)}, max {lags[-1]} (n={len(lags)})")
    else:
        out.append("- Newest play lag: not measured (no live game in any sample)")
    if up is not None:
        out.append(f"- Upstream requests the Worker made during the run: {up} ({up / max(a.minutes, 1e-9):.2f} per minute; the gate allows at most 60 per minute)")
    stale = [r for r in rows if r["board_stale"] or r["game_stale"]]
    out.append(f"- Stale samples: {len(stale)}; backoff seen in {sum(1 for r in rows if (r['backoff_s'] or 0) > 0)} samples")
    if not live:
        out.append("")
        out.append("**No live game was on the board, so this run does not evaluate the 99% pass criterion for live play.** It only shows the Worker answers and the cache works.")
    text = "\n".join(out)
    print(text)
    summ = os.environ.get("GITHUB_STEP_SUMMARY")
    if summ:
        with open(summ, "a", encoding="utf-8") as f:
            f.write(text + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
