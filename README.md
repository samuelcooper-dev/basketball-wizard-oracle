# Basketball Wizard: The Oracle

A free NBA prediction project with a public record. It predicts game winners and player points, rebounds and assists, freezes each prediction before tipoff, and grades itself afterwards in a ledger anyone can read. Three models predict the same games so they can be compared on identical rows.

Live site: **https://basketball-wizard-oracle.pages.dev** (Cloudflare Pages, deployed by GitHub Actions on every push to master).

Status: the data pipeline, the models, the ledger, the start screen, Tonight, The Arena (live games), Oracle's Record (`/record`) and Versus over time (`/versus`) are built. The live Worker is written and tested but not yet deployed (see Known limitations). Heroes, Trials and Duel are "coming soon" pages.

## Problem

Most prediction sites publish picks and later quietly show only the hits. I wanted the opposite: every prediction is stored with a timestamp before tipoff, never edited, and graded by rules that can be changed without touching history. The project also asks a plain question that is easy to dodge: does a neural network beat a simple statistical model, and either of them beat Elo, on a small amount of data? The answer is reported with its uncertainty, including when it is "no".

## Tech stack

- Pipeline: Python 3.12, pandas, scikit-learn, PyTorch (CPU), SciPy. Tests with pytest.
- Data: ESPN's unofficial public API for schedules, box scores and live injury status. Historical injury reports from SportsDataverse's compilation of the official NBA report (see `DATA_SOURCES.md`).
- Automation: GitHub Actions. A nightly job ingests and grades. A lock job runs every 30 minutes on game evenings and freezes predictions. Output is JSON committed under `public/data/`.
- Frontend: Vite, React 19, TypeScript (strict), Tailwind 4, shadcn/ui with the 8bitcn registry. One theme file (`src/styles/tokens.css`), no hand written component CSS. Hosted on Cloudflare Pages.
- Live: a Cloudflare Worker with one Durable Object (`worker/`) relays ESPN's scoreboard and game summary under strict rate limits. Written and tested, not yet deployed. Planned, not built: Supabase for the friend duel.
- Cost: nothing. No paid APIs, no runtime LLM calls.

## How it works

1. **Ingest.** Final games and box scores are cached in `pipeline/cache/*.csv.gz`.
2. **Lock.** A scheduled run looks for games that tip off in 15 to 125 minutes and have no stored prediction. It reads the injury report as it stands, trains all three models on games before that moment, and freezes the predictions together with the real lock time. A stored prediction is never rewritten.
3. **Grade.** After the game, the actual result is added to the ledger. The ledger stores raw predictions, 80% intervals and actuals. Win or loss is computed when displayed, from `config/tolerances.json`.
4. **Compare.** `versus.json` holds paired comparisons of the three models on the rows they all predicted. A gap smaller than two paired standard errors is labeled "within noise", and no leader is named under 100 graded predictions.

The three contenders get the same features and the same training cutoff:

- **baseline**: Elo for games, a season average with an 80% interval for players.
- **statistical**: logistic regression and a ridge margin for games. For players, minutes (ridge) times a per-minute rate (Poisson regression), with a negative binomial interval.
- **mlp**: a small PyTorch network trained with a Gaussian negative log likelihood. It is a trained neural network and is labeled as one.

Game win probabilities are then calibrated with Platt scaling, fitted walk-forward on earlier games only (see Results).

Features added in Phase 1.6, identical for the statistical model and the MLP: the player's own injury status, the share of the team's recent minutes belonging to teammates listed Out, rest days, a back-to-back flag, and rolling minutes. Minutes are predicted separately from the per-minute rate.

## Key technical decisions

- **Predictions are frozen by the clock, not by the nightly run.** The earlier design predicted once a night, which cannot see the injury report that comes out near tipoff. Lock runs record the real lock time. A game that no run catches has no live prediction, and the nightly run counts these (`started_without_a_locked_prediction`).
- **No leakage, tested.** Tests corrupt every row after a cutoff and check that features and predictions do not change. This includes injury lookups, which never read a report row stamped after the lock.
- **Two injury sources are never blended inside one lookup, and they share one scale.** ESPN reports Out and Day-To-Day. The official report's five statuses are collapsed onto those two for training and the backtest, so live and backtest inputs are the same variable. The sources can still disagree on who is listed.
- **Calibration is walk-forward.** For a game on date D the Platt calibrator is fitted on raw out-of-sample probabilities for games before D, never on the period being scored.
- **Start screen and audio.** The ENTER click starts the music, because browsers require a gesture. A missing or blocked file is ignored. Mute is remembered in `localStorage` inside try/catch, and reduced motion turns off the drift, embers and lightning. No music track is shipped yet (see `public/audio/LICENSES.md`).
- **Only status fields are stored.** The injury log keeps player id, team id, status and fetch time. Commentary text is dropped when the data is read and is never written or published.
- **Grading is a display-time rule.** Changing a tolerance regrades all history. Python (`pipeline/grading.py`) and the browser (`src/lib/grading.ts`) agree on 2,009 of 2,009 random cases.
- **DNP is voided, not scored as a miss.** A player with 0 minutes or no box score gets status "dnp", is excluded from every record and error metric, and is counted separately. A player who plays limited minutes is still graded.
- **The ablation decides what is claimed.** The injury features were measured with and without, for all three models, and the result is reported as it came out (below).
- **Backfilled results stay apart from the live record.** The backtest is a walk-forward replay with a nominal lock 90 minutes before tipoff. It never counts toward the live record.

## Results

All numbers come from the ledger and `public/data/*.json`. Backtest window: 2026-10-20 to 2026-12-17, daily refit, **399 games and 6,190 player lines per stat**, game probabilities Platt calibrated, injury status on the two-level scale. It is a backtest, not a live record. The live record so far is 3 games from before the lock runs existed, far under the 100 needed to claim anything.

| Metric (lower is better) | Baseline | Statistical | MLP | Verdict |
|---|---|---|---|---|
| Game Brier | **0.2265** | 0.2286 | 0.2278 | within noise |
| Game log loss | **0.6463** | 0.6502 | 0.6494 | within noise |
| Margin MAE | 11.579 | 11.590 | 11.579 | within noise |
| Points MAE | 5.111 | 5.025 | **4.962** | MLP leading |
| Rebounds MAE | 2.009 | 1.983 | **1.955** | MLP leading |
| Assists MAE | 1.507 | 1.499 | **1.467** | MLP leading |

On games, no model beats Elo, and with calibration Elo is nominally first (all within noise). The MLP does not beat the statistical model on games. On players, the MLP is ahead of both by more than two paired standard errors. Those standard errors treat lines as independent, and the game-clustered bootstrap in the ablation gave standard errors 1.02 to 1.13 times larger, so the player lead stands but the intervals are a little wider than shown. The 80% intervals cover 77 to 78% (baseline), 79 to 82% (statistical) and 81 to 83% (MLP) of actuals.

### Are the win probabilities calibrated? (`public/data/calibration.json`)

Picked-side reliability, backtest. Confidence is the model's probability for its pick, and hit rate is how often the pick won.

| Model | Confidence 0.7 to 0.9 | Before scaling | After Platt scaling |
|---|---|---|---|
| Baseline (Elo) | 170 to 186 games, about 79% claimed | 64.1% won | 67.2% won |
| Statistical | 187 / 185 games, about 79% claimed | 67.4% won | 69.2% won |
| MLP | 191 / 175 games, about 79% claimed | 68.1% won | 70.9% won |

Scaling improved Brier for Elo (-0.0081, 95% interval -0.0160 to -0.0005) and the MLP (-0.0026, -0.0048 to -0.0005), and did nothing measurable for the statistical model (-0.0005, -0.0017 to +0.0007). **The 0.7 to 0.9 overconfidence is reduced by 2 to 3 points, not fixed**: the picks still win about 10 points less often than claimed. I do not know the cause. Platt was chosen up front for sample size. Isotonic was computed for comparison only. It scored worse than Platt on Brier for every model, and worse than no scaling for the statistical model and the MLP, so it is not shipped.

### Do the injury features help? (`public/data/ablation.json`)

Same backtest with and without the injury features, on the two-level scale ESPN provides live. Difference is with minus without on an error metric, so negative means they helped. The interval is a 95% game-clustered bootstrap (whole games resampled, 4,000 times), and a result is "within noise" unless the interval excludes 0. These use raw game probabilities, before calibration.

| Model | Metric | Without | With | Difference (95% interval) | Verdict |
|---|---|---|---|---|---|
| Statistical | Game Brier | 0.2268 | 0.2291 | +0.0023 (-0.0020 to +0.0068) | within noise |
| Statistical | Points MAE | 5.076 | 5.025 | -0.051 (-0.074 to -0.029) | helped, 1.0% |
| Statistical | Rebounds MAE | 1.990 | 1.983 | -0.0066 (-0.0131 to -0.0003) | helped, 0.3%, barely |
| Statistical | Assists MAE | 1.509 | 1.499 | -0.0106 (-0.0154 to -0.0057) | helped, 0.7% |
| MLP | Game Brier | 0.2280 | 0.2304 | +0.0025 (-0.0020 to +0.0071) | within noise |
| MLP | Points MAE | 5.053 | 4.962 | -0.091 (-0.116 to -0.066) | helped, 1.8% |
| MLP | Rebounds MAE | 1.969 | 1.955 | -0.0145 (-0.0222 to -0.0071) | helped, 0.7% |
| MLP | Assists MAE | 1.479 | 1.467 | -0.0118 (-0.0172 to -0.0064) | helped, 0.8% |

Moving from five statuses to two changed nothing material (points -0.051 and -0.091 before and after). The baseline takes no injury features, so its two arms are identical. The player gains are small. On games the features did not help: Brier was slightly worse for both learned models, inside the noise. I did not switch them off for games, because choosing that from the window I score on would be tuning on the test set. The three extra games in this run (the window now ends 2026-12-17) are why the baselines moved by a few thousandths.

### Cost and size

- Nightly job on GitHub Actions, Python 3.12: 1 min 51 s (64 tests 56 s, pipeline 6 s, CPU PyTorch install 23 s).
- Idle lock check: 32 s. Full backtest of all three models plus the one-time calibration burn-in: 1,347 s locally on a laptop (MLP 370 s of fitting). The burn-in is cached in `pipeline/cache/calib_hist.csv.gz`.
- Injury history committed: about 75 KB plus 20 KB. Live injury log: under 1 KB for a full report.

## The Arena (Phase 3)

Live games with a rate limited relay, a live win probability and live player projections. The page `/arena` takes `?game=<ESPN id>`.

**The relay (`worker/`).** One Durable Object receives every request, so the limits hold across all viewers: at most 1 upstream request per second overall, a game or board no more than every 15 seconds, snapshots shared by all viewers with a 15 s TTL (60 s at halftime, 30 s in timeouts), a game fetched only when someone asks for it. A 429 or 403 starts an exponential backoff with no upstream calls at all, and the last good copy is served marked stale. KV holds only a last-good copy, written at most every 2 minutes per key. `LIVE_ENABLED = "false"` is the kill switch. `/api/status` serves request counts per hour and the last upstream status, `/api/probe` is what `.github/workflows/probe.yml` calls. The full rules are in SPEC.md under "Live data plan (rate limit safe)".

**The page.** Scoreboard with leading and trailing state, quarter and clock, a game rail by date, a combat-log feed that follows the action and pauses when you scroll up (with a count of new plays), a live box score, a shot chart (ESPN does send shot coordinates, `coordinate.x` and `.y`), "Updated N s ago", and a stale banner when a poll fails or the relay serves an old copy. Polling is every 15 s for a live game, slower at halftime and in timeouts, off while the tab is hidden, and off when the game is not live. Play ratings are simple rules (dunk, three, and-one, steal, block, clutch, lead change), not a model, and the rules are printed on the page.

**Live win probability.** A Brownian motion on the score margin: `p = Phi(margin / (sigma * sqrt(t)) + Phi^-1(p_pre) * sqrt(t / 48))`, where `t` is minutes left, `p_pre` is the headline statistical model's pre-game probability, and `sigma` is one number fitted on earlier games. It is a statistical model, not a neural network. The Python reference is `pipeline/live_eval.py` and the TypeScript copy is checked against it with golden cases (`scripts/check_live_lib.ts`).

Evaluation: 200 past games from the backtest window (2026-10-20 to 2026-12-17), spread evenly across it, fetched serially at no more than 1 request per second and cached on disk (300 requests in all across two runs, all HTTP 200). 9 overtime games excluded, 191 used. `sigma` = 2.68 points per square-root minute, fitted by log loss on the earliest 114 games, then scored on the **latest 77 games (2026-11-21 to 2026-12-17)**. Brier (lower is better; 0.25 is a coin flip), with a 95% interval from resampling whole games for the gap to the pre-game number:

| Game time played | Live model | Pre-game number only | Score only (no prior) | Live minus pre-game (95%) |
|---|---|---|---|---|
| 0 to 6 min | 0.257 | 0.269 | 0.234 | -0.012 (-0.025 to 0.000) |
| 6 to 12 | 0.241 | 0.269 | 0.220 | -0.028 (-0.053 to -0.004) |
| 12 to 18 | 0.232 | 0.269 | 0.215 | -0.037 (-0.076 to 0.003) |
| 18 to 24 | 0.212 | 0.269 | 0.200 | -0.057 (-0.097 to -0.013) |
| 24 to 30 | 0.209 | 0.269 | 0.200 | -0.060 (-0.107 to -0.012) |
| 30 to 36 | 0.176 | 0.269 | 0.173 | -0.094 (-0.145 to -0.043) |
| 36 to 42 | 0.115 | 0.269 | 0.112 | -0.154 (-0.205 to -0.100) |
| 42 to 48 | 0.073 | 0.269 | 0.071 | -0.196 (-0.245 to -0.149) |
| All states | 0.189 | 0.269 | 0.178 | |

What this does and does not show: once the game is under way the score margin beats the pre-game number clearly, as it should. **The pre-game prior did not help**: with no prior at all the same model scored better in every bucket (clearly in the first 30 minutes, by 0.002 to 0.003 after), and the pre-game number itself scored 0.269 on this window, worse than a coin flip, so the test window was hard for the pre-game model. On the earlier 114 games the pre-game number scored 0.213. I did not tune anything on the test games. Overtime, possession, fouls and lineups are not modelled, 77 games is small, and the reliability table in `public/data/live_eval.json` shows the model overstates home leads on this sample (a stated 0.8 to 0.9 home win chance came true 68% of the time; states within a game are correlated, so the bins hold far fewer independent observations than their counts suggest).

**Live player projections.** A heuristic, not a trained model, and not evaluated. The pre-game rate (prediction divided by expected minutes) counts as 12 minutes of play and is blended with the player's rate so far; the pace is the stat so far plus that rate times the minutes still expected, capped by the game clock. Expected minutes are the player's last-10 average, because the stored pre-game record has no minutes forecast. The interval shown is the pre-game 80% interval and does not move. The page labels it "Heuristic" and says so.

**Tested.** Locally, against real ESPN (the Worker under `wrangler dev`): 24 simultaneous requests produced 4 upstream requests, spaced at least 1 s apart; a 5 minute probe of the Worker returned 200 on 20 of 20 samples. Against a local mock upstream: a forced 429 produced exactly one failed upstream call, then 120 s of backoff with stale data served; the kill switch returned 503 with no upstream calls; a replayed live game polled every 15 s and grew its play list; a stale snapshot never replaced newer plays. The delay from a play to the screen is measurable (ESPN sends a wall-clock time on every play) but has not been measured, because no live game has been available since the Worker was written (see STATUS.md).

## Oracle's Record and Versus (Phase 4)

**Oracle's Record** (`/record`). A headline record per model (baseline, statistical, MLP) for the live ledger and, in a separate card, the backfilled backtest. They are never summed. Each shows game picks and points, rebounds and assists as wins, losses and a separate DNP count. Below it, a filtered view grades the ledger rows in the browser from the stored prediction, interval and actual, with filters for record (live or backfilled), model, stat, team, date range and result, plus a tolerance toggle (interval or percent) that reads the rules from `config/tolerances.json` through `accuracy.json`. Every filter is in the address (`/record?origin=backfilled&stat=pts&tol=percent&model=baseline,mlp`), so a view can be shared, and a bare `/record` is the default. Only the monthly ledger shards a date range needs are fetched. The result filter narrows the list of results and not the counts, so a Wins filter cannot fake a perfect record. No winner is named from a win rate: under 100 graded predictions it says so, and in interval mode the player win rate is the interval coverage, about 80% by design.

**Versus over time** (`/versus`). Who is ahead per metric with the paired-gap label; rolling error per model (14 game dates) with 95% bands from a game-clustered bootstrap (`pipeline/bands.py`, 2,000 resamples of whole games, seed fixed, same rows for every model); the gap to the baseline with its own paired band, where a band across zero is "within noise"; a learning curve of error against months of training data with the paired standard error stored per point; a calibration chart per model (raw and as shipped) with the 70 to 90% band marked, and the sentence about it generated from `calibration.json`. The methods panel (DNP voiding, lock time, no confirmed lineups, Elo within noise) is built from `limitations.json` and `versus.json`; no number in it is typed in the page.

**What the data says** (backtest, 2026-10-20 to 2026-12-17, 399 games, rolling windows of at least 20 games, 53 windows):

| Metric | Statistical vs baseline: windows clear of zero | MLP vs baseline: windows clear of zero |
|---|---|---|
| Points MAE | 16 of 53 (all better) | 51 of 53 (all better) |
| Rebounds MAE | 11 of 53 (all better) | 45 of 53 (all better) |
| Assists MAE | 4 of 53 (all better) | 38 of 53 (all better) |
| Game Brier | 1 of 53 | 0 of 53 |

Game Brier: no model is clearly ahead of Elo, and the MLP never is. The windows overlap, so a run of clear windows is one finding repeated, not 51 independent ones. The MLP's lead on points narrows through December (the gap to the baseline in the last windows is small). Learning curve (fixed test set, 199 games): every gap to the baseline is within noise at every training size, for both learned models, including the one-month fits that look best. Calibration: at 70 to 90% stated confidence the picked side won 64.1% of 170 (baseline), 67.4% of 187 (statistical) and 68.1% of 191 (MLP) games before scaling, and 67.2%, 69.2% and 70.9% as shipped, against about 79% claimed.

**Phase 4 limitations.** Overlapping windows are not independent. Player-line bands treat only whole games as units, which is right for correlation inside a game but not across a team's nights. Windows under 20 games are not drawn. The learning curve test set is 199 games, and its player standard errors treat lines as independent. The learning curve was re-run to add standard errors and the MLP numbers moved by up to 0.002 Brier from the previous run (training is not bit-for-bit repeatable). The team filter on game picks matches either side of the game, while the per-team table in `accuracy.json` uses the home team only. The live record is 3 games, so nothing on either page is a live verdict.

**Page performance** (Lighthouse mobile, local production build, simulated throttling, headless Chrome). Record: performance 70 to 71, accessibility 100, best practices 100, CLS 0.001, LCP 4.2 s, TBT about 600 ms. Versus: performance 65 to 67, accessibility 100, best practices 100, CLS 0, LCP 4.3 s, TBT 750 to 880 ms. The charts library is its own 110 KB gzip chunk loaded only when a chart nears the viewport. The Tonight page, which was not touched, scored 67 to 70 on the same machine in the same session (it scored 82 to 88 in Phase 3), so the machine is slower today and these numbers are not comparable with the older table.

## Known limitations

These are also published as `public/data/limitations.json`, which reads its sizes from the ledger.

- **No confirmed lineups or projected minutes before tipoff.** Injury and rest status can be late, wrong or missing.
- **Anything after the lock is invisible.** Late scratches, rest decisions announced later, and in-game injuries. A scratched player is voided as a DNP. A player who leaves early with limited minutes is still graded.
- **Blowouts shorten minutes and the minutes model does not account for it.** It uses recent minutes and injury context, not the predicted margin.
- **Unofficial, free data that can break.** ESPN's endpoints can change without notice. Every fetch has a timeout and the site is meant to show a last-updated state.
- **Injury inputs are coarse and come from two sources.** Both are on ESPN's two-level scale, but the sources can disagree on who is listed and when, so live performance may differ from the backtest.
- **Small gaps are noise.** Differences under two paired standard errors are labeled "within noise", and no leader is named under 100 graded predictions. Player-line standard errors are somewhat too small (the clustered bootstrap is 1.02 to 1.13 times wider).
- **Win probabilities are still overconfident at 70 to 90 percent.** Platt scaling reduced it by 2 to 3 points but picks still win about 10 points less often than claimed. Cause unknown.
- **Backfilled is not live.** The backtest is a replay with a nominal lock. Only predictions frozen before tipoff count toward the record.
- **DNP predictions are voided:** 340 player-games in the backtest, 3 live so far.
- **The NBA's terms for the injury report are unresolved.** nba.com blocked automated reading of its terms. Only thin derived status rows are committed, never the raw reports. See `DATA_SOURCES.md`.
- **The Arena is unproven on a real live game.** The relay and page were tested against real ESPN finals and a mock live game, not a live NBA game. The Worker is not deployed yet (no workers.dev subdomain on the account), so the live site shows its offline state.
- **Live win probability is lightly tested.** 77 held-out games, one stretch of one season, overtime excluded, the pre-game prior did not help on the sample, and possession and lineups are not modelled.
- **Live player projections are an unevaluated heuristic.** Minutes use the last-10 average.
- **The Record and Versus pages are backtest evidence.** The live record has 3 games. Overlapping rolling windows are not independent, and the learning-curve and player standard errors are probably somewhat too small. See the Phase 4 section.
- **Not betting advice. Not affiliated with, endorsed by, or sponsored by the NBA or ESPN.**
- Models were developed on Python 3.14 locally and run on 3.12 in CI. Small numeric differences in the MLP are possible.

## Screenshots

Captured with Playwright from a production build, zero console errors on every page. The Arena shots replay a finished game through a local mock upstream so it looks live: the scoreboard there combines final scores with partial plays, which a real feed would not.

| | 390 px | 1440 px |
|---|---|---|
| Start screen | ![start 390](docs/screenshots/start-390.png) | ![start 1440](docs/screenshots/start-1440.png) |
| Tonight, details open | ![tonight 390](docs/screenshots/tonight-390.png) | ![tonight 1440](docs/screenshots/tonight-1440.png) |
| The Arena, replaying a live game | ![arena 390](docs/screenshots/p3-arena-live-390.png) | ![arena live](docs/screenshots/p3-arena-live-1440.png) |
| Arena: stale banner (feed forced to fail) | | ![stale](docs/screenshots/p3-arena-stale-1440.png) |
| Arena: projections and shot chart | | ![proj](docs/screenshots/p3-arena-projections-1440.png) ![shots](docs/screenshots/p3-arena-shotchart-1440.png) |
| Tonight (also at `/tonight`) | ![t390](docs/screenshots/p3-tonight-390.png) | ![t1440](docs/screenshots/p3-tonight-1440.png) |
| Oracle's Record (filtered by URL) | ![r390](docs/screenshots/p4-record-390.png) | ![r1440](docs/screenshots/p4-record-1440.png) |
| Versus over time | ![v390](docs/screenshots/p4-versus-390.png) | ![v1440](docs/screenshots/p4-versus-1440.png) |
| Live site | | ![live](docs/screenshots/live-1440.png) |

## Live link

https://basketball-wizard-oracle.pages.dev

## Run it

```
# Record helpers check: pnpm dlx tsx --tsconfig tsconfig.app.json scripts/check_record_lib.ts
# Re-run only the learning curve: python -m pipeline.run --learning-curve
# Worker (needs Node): cd worker && pnpm install && pnpm exec wrangler dev --port 8787
# App against it: VITE_LIVE_API=http://localhost:8787 pnpm build && pnpm exec vite preview --port 4173
# Live win probability evaluation (fetches at most 1 request per second, cached): python -m pipeline.live_eval --games 200
# Probe: python scripts/live_probe.py --url <worker url> --minutes 5

pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt pytest
python -m pytest tests -q
python -m pipeline.run --backtest   # rebuild the backfilled ledger (add --refresh-calib to recompute the calibration burn-in)
python -m pipeline.run --ablation   # injury features on and off
python -m pipeline.run              # nightly: ingest, grade, log injuries
python -m pipeline.run --lock       # freeze predictions for games tipping off soon
```
