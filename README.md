# Basketball Wizard: The Oracle

A free NBA prediction project with a public record. It predicts game winners and player points, rebounds and assists, freezes each prediction before tipoff, and grades itself afterwards in a ledger anyone can read. Three models predict the same games so they can be compared on identical rows.

Live site: **https://basketball-wizard-oracle.pages.dev** (Cloudflare Pages, deployed by GitHub Actions on every push to master).

Status: the data pipeline, the models, the ledger and the first pages (start screen and Tonight) are built. The Arena, Heroes, Oracle's Record, Trials and Duel are "coming soon" pages.

## Problem

Most prediction sites publish picks and later quietly show only the hits. I wanted the opposite: every prediction is stored with a timestamp before tipoff, never edited, and graded by rules that can be changed without touching history. The project also asks a plain question that is easy to dodge: does a neural network beat a simple statistical model, and either of them beat Elo, on a small amount of data? The answer is reported with its uncertainty, including when it is "no".

## Tech stack

- Pipeline: Python 3.12, pandas, scikit-learn, PyTorch (CPU), SciPy. Tests with pytest.
- Data: ESPN's unofficial public API for schedules, box scores and live injury status. Historical injury reports from SportsDataverse's compilation of the official NBA report (see `DATA_SOURCES.md`).
- Automation: GitHub Actions. A nightly job ingests and grades. A lock job runs every 30 minutes on game evenings and freezes predictions. Output is JSON committed under `public/data/`.
- Frontend: Vite, React 19, TypeScript (strict), Tailwind 4, shadcn/ui with the 8bitcn registry. One theme file (`src/styles/tokens.css`), no hand written component CSS. Hosted on Cloudflare Pages.
- Planned, not built: a Cloudflare Worker for live scores, Supabase for the friend duel.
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
- **Not betting advice. Not affiliated with, endorsed by, or sponsored by the NBA or ESPN.**
- Models were developed on Python 3.14 locally and run on 3.12 in CI. Small numeric differences in the MLP are possible.

## Screenshots

Captured with Playwright from a production build, zero console errors on every page.

| | 390 px | 1440 px |
|---|---|---|
| Start screen | ![start 390](docs/screenshots/start-390.png) | ![start 1440](docs/screenshots/start-1440.png) |
| Tonight, details open | ![tonight 390](docs/screenshots/tonight-390.png) | ![tonight 1440](docs/screenshots/tonight-1440.png) |
| Coming soon page (The Arena) | ![arena 390](docs/screenshots/arena-390.png) | ![arena 1440](docs/screenshots/arena-1440.png) |
| Live site | | ![live](docs/screenshots/live-1440.png) |

## Live link

https://basketball-wizard-oracle.pages.dev

## Run it

```
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt pytest
python -m pytest tests -q
python -m pipeline.run --backtest   # rebuild the backfilled ledger (add --refresh-calib to recompute the calibration burn-in)
python -m pipeline.run --ablation   # injury features on and off
python -m pipeline.run              # nightly: ingest, grade, log injuries
python -m pipeline.run --lock       # freeze predictions for games tipping off soon
```
