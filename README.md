# Basketball Wizard: The Oracle

A free NBA prediction project with a public record. It predicts game winners and player points, rebounds and assists, freezes each prediction before tipoff, and grades itself afterwards in a ledger anyone can read. Three models predict the same games so they can be compared on identical rows.

Status: the data pipeline, the models and the ledger are built. The website is still a scaffold (Phase 2 has not started). **There is no live URL**: the Cloudflare Pages deploy is blocked because no Cloudflare credentials are available to this project.

## Problem

Most prediction sites publish picks and later quietly show only the hits. I wanted the opposite: every prediction is stored with a timestamp before tipoff, never edited, and graded by rules that can be changed without touching history. The project also asks a plain question that is easy to dodge: does a neural network beat a simple statistical model, and either of them beat Elo, on a small amount of data? The answer is reported with its uncertainty, including when it is "no".

## Tech stack

- Pipeline: Python 3.12, pandas, scikit-learn, PyTorch (CPU), SciPy. Tests with pytest.
- Data: ESPN's unofficial public API for schedules, box scores and live injury status. Historical injury reports from SportsDataverse's compilation of the official NBA report (see `DATA_SOURCES.md`).
- Automation: GitHub Actions. A nightly job ingests and grades. A lock job runs every 30 minutes on game evenings and freezes predictions. Output is JSON committed under `public/data/`.
- Frontend (scaffold only so far): Vite, React, TypeScript, Tailwind, shadcn/ui with the 8bitcn registry.
- Planned, not built: Cloudflare Pages and a Cloudflare Worker for live scores, Supabase for the friend duel.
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

Features added in Phase 1.6, identical for the statistical model and the MLP: the player's own injury status, the share of the team's recent minutes belonging to teammates listed Out, rest days, a back-to-back flag, and rolling minutes. Minutes are predicted separately from the per-minute rate.

## Key technical decisions

- **Predictions are frozen by the clock, not by the nightly run.** The earlier design predicted once a night, which cannot see the injury report that comes out near tipoff. Lock runs record the real lock time. A game that no run catches has no live prediction, and the nightly run counts these (`started_without_a_locked_prediction`).
- **No leakage, tested.** Tests corrupt every row after a cutoff and check that features and predictions do not change. This includes injury lookups, which never read a report row stamped after the lock.
- **Two injury sources are never blended inside one lookup.** The backtest uses the official report history (five statuses). Live runs use ESPN (two statuses). That difference is a known limitation, not hidden.
- **Only status fields are stored.** The injury log keeps player id, team id, status and fetch time. Commentary text is dropped when the data is read and is never written or published.
- **Grading is a display-time rule.** Changing a tolerance regrades all history. Python (`pipeline/grading.py`) and the browser (`src/lib/grading.ts`) agree on 2,009 of 2,009 random cases.
- **DNP is voided, not scored as a miss.** A player with 0 minutes or no box score gets status "dnp", is excluded from every record and error metric, and is counted separately. A player who plays limited minutes is still graded.
- **The ablation decides what is claimed.** The injury features were measured with and without, for all three models, and the result is reported as it came out (below).
- **Backfilled results stay apart from the live record.** The backtest is a walk-forward replay with a nominal lock 90 minutes before tipoff. It never counts toward the live record.

## Results

All numbers come from the ledger and `public/data/*.json`. Backtest window: 2026-10-20 to 2026-12-16, daily refit, **396 games and 6,143 player lines per stat**. It is a backtest, not a live record. The live record so far is 3 games from before the lock runs existed, far under the 100 needed to claim anything.

| Metric (lower is better) | Baseline | Statistical | MLP | Verdict |
|---|---|---|---|---|
| Game Brier | 0.2344 | **0.2292** | 0.2305 | within noise |
| Game log loss | 0.6655 | **0.6528** | 0.6587 | within noise |
| Margin MAE | **11.616** | 11.638 | 11.626 | within noise |
| Points MAE | 5.109 | 5.024 | **4.961** | MLP leading |
| Rebounds MAE | 2.009 | 1.984 | **1.955** | MLP leading |
| Assists MAE | 1.506 | 1.498 | **1.466** | MLP leading |

On games, no model clearly beats Elo, and the MLP does not beat the statistical model. On players, the MLP is ahead of both by more than four paired standard errors, but those standard errors treat lines as independent and lines from one game are correlated, so they are probably too small. The 80% intervals cover 77 to 78% (baseline), 79 to 82% (statistical) and 81 to 83% (MLP) of actuals.

### Do the injury features help? (`public/data/ablation.json`)

Same backtest with and without the injury features. Difference is with minus without on an error metric, so negative means they helped.

| Model | Metric | Without | With | Difference (SE) | Verdict |
|---|---|---|---|---|---|
| Statistical | Game Brier | 0.2271 | 0.2292 | +0.0021 (0.0023) | within noise |
| Statistical | Points MAE | 5.075 | 5.024 | -0.051 (0.011) | helped, 1.0% |
| Statistical | Rebounds MAE | 1.990 | 1.984 | -0.0064 (0.0029) | helped, 0.3% |
| Statistical | Assists MAE | 1.509 | 1.498 | -0.0106 (0.0024) | helped, 0.7% |
| MLP | Game Brier | 0.2282 | 0.2305 | +0.0024 (0.0023) | within noise |
| MLP | Points MAE | 5.051 | 4.961 | -0.090 (0.012) | helped, 1.8% |
| MLP | Rebounds MAE | 1.970 | 1.955 | -0.0143 (0.0035) | helped, 0.7% |
| MLP | Assists MAE | 1.478 | 1.466 | -0.0116 (0.0027) | helped, 0.8% |

The baseline takes no injury features, so its two arms are identical. The player gains are small, about 1 to 2% on points. On games the features did not help: Brier was slightly worse for both learned models, inside the noise. I did not switch them off for games, because choosing that from the same window I am scoring on would be tuning on the test set. A later phase can decide it on new data.

### Cost and size

- Nightly job on GitHub Actions, Python 3.12: 1 min 51 s (64 tests 56 s, pipeline 6 s, CPU PyTorch install 23 s).
- Idle lock check: 32 s. Full backtest of all three models: 238 s locally (MLP 204 s, statistical 24 s).
- Injury history committed: about 75 KB plus 20 KB. Live injury log: under 1 KB for a full report.

## Known limitations

These are also published as `public/data/limitations.json`, which reads its sizes from the ledger.

- **No confirmed lineups or projected minutes before tipoff.** Injury and rest status can be late, wrong or missing.
- **Anything after the lock is invisible.** Late scratches, rest decisions announced later, and in-game injuries. A scratched player is voided as a DNP. A player who leaves early with limited minutes is still graded.
- **Blowouts shorten minutes and the minutes model does not account for it.** It uses recent minutes and injury context, not the predicted margin.
- **Unofficial, free data that can break.** ESPN's endpoints can change without notice. Every fetch has a timeout and the site is meant to show a last-updated state.
- **Backtest and live injury data differ.** The backtest uses the official report (five statuses), live runs use ESPN (two). The features were measured on the first and used on the second.
- **Small gaps are noise.** Differences under two paired standard errors are labeled "within noise", and no leader is named under 100 graded predictions. Player-line standard errors are probably too small.
- **Backfilled is not live.** The backtest is a replay with a nominal lock. Only predictions frozen before tipoff count toward the record.
- **DNP predictions are voided:** 338 player-games in the backtest, 3 live so far.
- **The NBA's terms for the injury report are unresolved.** nba.com blocked automated reading of its terms. Only thin derived status rows are committed, never the raw reports. See `DATA_SOURCES.md`.
- **Not betting advice. Not affiliated with, endorsed by, or sponsored by the NBA or ESPN.**
- Models were developed on Python 3.14 locally and run on 3.12 in CI. Small numeric differences in the MLP are possible.

## Screenshots

There is no product UI yet, only the start-screen scaffold. Captured with Playwright, zero console errors.

| 390 px | 1440 px |
|---|---|
| ![scaffold at 390px](docs/screenshots/scaffold-390.png) | ![scaffold at 1440px](docs/screenshots/scaffold-1440.png) |

## Live link

None. The Cloudflare Pages deploy is blocked until `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` exist as GitHub secrets. `deploy.yml` and `wrangler.toml` are ready and skip with a warning until then.

## Run it

```
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt pytest
python -m pytest tests -q
python -m pipeline.run --backtest   # rebuild the backfilled ledger
python -m pipeline.run --ablation   # injury features on and off
python -m pipeline.run              # nightly: ingest, grade, log injuries
python -m pipeline.run --lock       # freeze predictions for games tipping off soon
```
