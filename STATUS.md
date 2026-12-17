# STATUS: Phases 0, 1 and 1.5

Written 2026-12-17. Phase 2 has not been started.

## Summary
- Phase 1.5 (statistical model, MLP challenger, ledger redesign, Versus data) is done and merged to master locally. It has **not been pushed**, so the new nightly workflow has not run in GitHub Actions yet.
- Phase 1 (pipeline and ledger) is done and verified in GitHub Actions.
- Phase 0 is done **except the Cloudflare Pages deploy, which is blocked**. No live URL exists.

## Phase 1.5: model vs model (2026-12-17)

### Headline result
On the 2026-10-20 to 2026-12-16 walk-forward backtest (396 games, 6,143 player lines per stat), **no model clearly beats the Elo baseline on games, and the MLP does not beat the statistical model on games.** The MLP leads on player rebounds and assists. Everything else is within noise. The gaps are small.

All three contenders see the same rows, the same features and the same training cutoff. The paired standard error comes from the per-game (or per-line) differences. "Leading" means the leader beats every rival by more than 2 paired standard errors with at least 100 graded predictions. Anything else is "within noise".

| Metric (lower is better) | Baseline | Statistical | MLP | Verdict |
|---|---|---|---|---|
| Game Brier (n=396) | 0.2344 | **0.2271** | 0.2282 | within noise (statistical vs baseline: 1.7 SE) |
| Game log loss | 0.6655 | **0.6477** | 0.6511 | within noise |
| Margin MAE | **11.616** | 11.710 | 11.743 | within noise, the Elo margin is best |
| Points MAE (n=6,143) | 5.109 | 5.075 | **5.050** | within noise (MLP beats baseline by 3 SE, but not the statistical model) |
| Rebounds MAE | 2.009 | 1.990 | **1.970** | **MLP leading** |
| Assists MAE | 1.506 | 1.509 | **1.478** | **MLP leading** |

- Brier skill against the baseline: statistical +3.1%, MLP +2.7%. Game pick rate: 63.4% baseline, 64.9% statistical, 63.9% MLP (informational only).
- The statistical model does not beat the baseline on assists (MAE 1.509 vs 1.506) or on margin.
- The MLP never beat the statistical model on games. On players it did on rebounds and assists.
- 80% interval coverage (target 0.80), pts / reb / ast: baseline 0.772 / 0.774 / 0.780, statistical 0.791 / 0.806 / 0.816, MLP 0.807 / 0.813 / 0.836. The baseline interval is now an 80% interval too (`season_avg_v2`), so interval grading compares like with like. Its old plus or minus 1 std band covered about 65%.
- Headline win rate in interval mode is the coverage, so it is about 80% for everyone **by construction**. It is not a skill number. MAE is the skill number.
- Secondary (percent tolerance) win rates are nearly identical across models: pts 31.8 / 31.5 / 32.1%, reb 60.6 / 60.6 / 60.8%, ast 75.1 / 75.6 / 75.3% (baseline / statistical / MLP). The baseline column reproduces the Phase 1 numbers exactly.

### Calibration: the 0.7 to 0.9 overconfidence is reduced, not fixed
Picked-side accuracy when the model's confidence was 0.7 to 0.9, pooled:

| Model | n | Mean confidence | Picked side won |
|---|---|---|---|
| Baseline (Elo) | 170 | 0.794 | 64.1% |
| Statistical | 191 | 0.793 | 67.0% |
| MLP | 198 | 0.796 | 67.7% |

- All three are still overconfident in that band, by 12 to 15 points. The 0.7 to 0.8 band is the worst: 61.1% / 58.9% / 55.5% right against about 75% claimed. With about 100 games per band the standard error is about 5 points, so this is not noise.
- The 0.8 to 0.9 band improved: baseline 68.0%, statistical 77.4%, MLP 80.4% right, against about 85% claimed.
- I do not know the cause. It may be a new-season shift (rosters changed, Elo regresses 25% each season), or it may be small samples. I did not tune on the backtest window to chase it.
- My earlier working note that the logistic fit "shrinks" Elo was wrong. On games before 2026-10-01 the fitted slope on Elo difference is 1.22 times Elo's own slope, with a -0.49 intercept. The calibration layer is a fit, not a shrink.
- Full bins for every model are in `public/data/versus.json` under `calibration`.

### Learning curve (`public/data/learning_curve.json`)
Fixed test set 2026-11-16 to 2026-12-16 (199 games, 3,158 player lines). Train on the most recent N months (1 month = 30 game dates) before it. Only about 8 months of data exist, so the last point is all of it. The baseline is not trained, so it is flat.

| Months | Train games | Brier statistical | Brier MLP | MLP pts / reb / ast MAE |
|---|---|---|---|---|
| 1 | 201 | 0.2470 | 0.2399 | 4.920 / 1.948 / 1.476 |
| 2 | 249 | 0.2475 | 0.2436 | 4.905 / 1.944 / 1.469 |
| 3 | 427 | 0.2559 | 0.2555 | 4.914 / 1.949 / 1.471 |
| 4 | 660 | 0.2581 | 0.2598 | 4.903 / 1.946 / 1.467 |
| 6 | 1,112 | 0.2519 | 0.2532 | 4.896 / 1.944 / 1.461 |
| 8 (7.97) | 1,395 | 0.2530 | 0.2532 | 4.900 / 1.939 / 1.461 |

Baseline Brier on this window is 0.2593, baseline MAE 4.948 / 1.972 / 1.475.
- Game Brier does not improve with more data, and the one-month fit is the best. With 199 test games the standard error is about 0.01, so I would not read anything into that ordering. The honest reading is that more history has not helped the game models yet.
- The MLP's player MAE improves slowly and steadily with more data (pts 4.920 to 4.900, reb 1.948 to 1.939, ast 1.476 to 1.461). The statistical model's player MAE is flat.

### What was built
- **Ledger schema 2.** One row per model per prediction: model, model_version, raw prediction, 80% interval, actual, origin. No result, tolerance or confidence is stored. Sharded by month under `public/data/ledger/{live,backfilled}/YYYY-MM.json` with `index.json`. Append-only, and the live origin can never be rebuilt.
- **Migration.** 19,839 schema 1 backfilled rows were converted with the backfilled flag kept and the old model name moved to `model_version`. The two stored prediction files were wrapped as baseline-only schema 2 records. After the new backtest, the baseline rows match the migrated rows exactly (396 of 396 game predictions and 19,443 of 19,443 player actuals, mean prediction difference 0.0).
- **Display-time grading.** `pipeline/grading.py` reads `config/tolerances.json` (interval and percent modes, headline and secondary per stat). `src/lib/grading.ts` is the browser mirror. They agree on 2,009 of 2,009 random cases. Editing the tolerances regrades every historical row without touching the ledger.
- **Statistical model** (`statistical`, `logit_v1` and `poisson_nb_v1`): logistic regression on Elo difference, rest and back-to-back flags, plus a ridge margin model. Players are predicted minutes (ridge) times a per-minute rate (Poisson regression), with a negative binomial interval fitted by maximum likelihood.
- **MLP** (`mlp`, `mlp_v1`): PyTorch on CPU, Gaussian negative log likelihood, mean and spread per output. A single fit takes about 4 s. It is a trained neural network, so it may be labelled as one.
- **Hyperparameters were chosen on 2025-26 holdouts (2026-01-01 to 2026-04-30), before the backtest window.** I did not tune on 2026-10-01 or later. On those holdouts the game models tied Elo (Brier 0.1801 statistical, 0.1829 MLP, 0.1797 Elo, and 0.2262 / 0.2283 / 0.2333 on the earlier window). I trimmed the statistical game features to Elo, rest and back-to-back after the form and pace features made it worse (0.1927 vs 0.1797).
- **Walk-forward backtest.** Daily refit. Each model trains on rows strictly before the day it predicts. Same refit dates, same training rows, same feature rows. Tests corrupt every row after a cutoff and check that features and predictions do not change, for all three models.
- **Versus JSON.** `versus.json` (per origin, common rows only: daily sums, cumulative and 14 day rolling series, Brier skill over time, calibration, who-is-ahead summary), `accuracy.json` (per model records, both grading modes, by team), `learning_curve.json`, `backtest.json`, `entities.json` (names live here once).
- **Nightly workflow** retrains and scores all three models, installs the CPU PyTorch wheel, and writes its wall time to the job summary.

### Runtime
| Job | Time |
|---|---|
| Nightly pipeline, local run (ingest, grade, all three models, outputs) | 22.0 s, of which 17.0 s is the three-model fit and predict |
| Full backtest plus learning curve (manual) | 257 s: walk-forward 234 s (MLP 213 s, statistical 12.7 s, baseline 0 s), learning curve 18.7 s |
| Tests (39) | about 45 s |

The nightly CI runtime is **not measured yet**. The workflow has not run since this change. Expect extra time for installing torch.

### Sizes before and after
| File | Before | After |
|---|---|---|
| `ledger.backfilled.json` (19,839 baseline rows) | 3,835,548 B raw, 580,085 B gzip | removed |
| `ledger/backfilled/*.json` (59,517 rows, 3 models) | n/a | 7,381,517 B raw, 690,722 B gzip, in 3 monthly shards (largest 4.0 MB raw, 374 KB gzip) |
| `accuracy.json` | 6 KB | 26 KB raw, 4.3 KB gzip |
| `versus.json` | n/a | 74 KB raw, 14.7 KB gzip |
| `learning_curve.json` | n/a | 4 KB |
| `public/brand/battle-banner` | 2,295,589 B PNG | 186,112 B WebP (original kept in `assets-src/`, not served) |

The ledger holds three times the rows in about twice the raw bytes. The Record and Versus pages only need `accuracy.json` and `versus.json` (under 100 KB raw). Shards are for drill-down, and a page fetches only the months it shows. Cloudflare serves them compressed.

### shadcn MCP
- I could not run `/mcp`, because it is an interactive command and no shadcn tools appear in this session's tool list. Project-scoped servers in `.mcp.json` need approval when a session starts.
- I tested the server directly instead. `npx shadcn@latest mcp`, started exactly as `.mcp.json` says, answers the MCP handshake as `shadcn` and lists 7 tools: `get_project_registries`, `list_items_in_registries`, `search_items_in_registries`, `view_items_in_registries`, `get_item_examples_from_registries`, `get_add_command_for_items`, `get_audit_checklist`. `components.json` has the `@8bitcn` registry.
- **I changed nothing in `.mcp.json`.** To confirm it yourself: restart Claude Code in this folder, approve the project server when asked, then run `/mcp`.

### Caveats for Phase 1.5
- The backtest is a backtest, not a record. The live ledger still has 0 rows. Tonight's games (2026-12-17) are the first that will be graded for all three models.
- The 2026-12-17 and 2026-12-18 stored predictions have the baseline from the first run and the other two models added at 21:33 UTC before tip-off. The baseline entries were checked and are byte-identical to the originals.
- The backtest does not apply ESPN "Out" exclusions, which only exist for upcoming games, so players who were out show up as voids (3,042 of 59,517 rows, 5%). Voids are never graded.
- The backfilled ledger was built locally on Python 3.14 and torch 2.16. CI runs 3.12. Tests pass locally on 3.14, and the CI run is untested. MLP numbers may differ slightly across platforms.
- The statistical logistic model needs scikit-learn 1.10 or newer (`requirements.txt` says so).
- Do not name a winner on the site for games until the live ledger has at least 100 graded games, and never from the backtest alone.

## What works (Phases 0 and 1)

### Phase 0
- Vite 8, React 19, TypeScript 7 (strict), Tailwind v4 scaffold. Production build passes.
- shadcn initialised (style radix-nova). `src/styles/tokens.css` is the only global CSS file.
- shadcn MCP init for Claude done. It wrote `.mcp.json`.
  - Caveat: I did not confirm it in `/mcp`. It did not appear in `claude mcp list`, which only shows user-scoped servers. Check it once in a fresh session.
- 8bitcn registry confirmed: `pnpm dlx shadcn@latest add @8bitcn/button` installed into `src/components/ui/8bit/`.
- Playwright MCP: connected. I took screenshots at 390 and 1440 and reviewed them, with zero console errors.
- Chrome DevTools MCP: connected. `list_pages` and `navigate_page` worked, with zero console errors.
- The hello-world page (8bitcn Button plus wizard logo) renders.
- Data source check run locally and in GitHub Actions. Results and the decided chain are in SPEC.md.

| Source | Local | GitHub Actions | Decision |
|---|---|---|---|
| ESPN scoreboard and summary | OK, CORS `*` | OK | Sole pipeline source and live source |
| nba_api (stats.nba.com) | OK (4.1s, 2460 rows) | BLOCKED (ReadTimeout) | Not used |
| cdn.nba.com liveData and staticData | 403 | 403 | Not used. Also 403 in real Chromium with every header variation I tried |
| balldontlie | 401 | 401 | Not used (needs a key) |
| Headshots on cdn.nba.com | 200 | 200 | Use them, with a silhouette fallback |

### Phase 1
- ESPN-only ingest into a committed cache (`pipeline/cache/*.csv.gz`, 949 KB).
  - 442 dates, 1,722 final games, 45,285 player rows.
  - Ingest took 75.5 s with 0 failures.
- Leak-free features: rolling stats use `shift(1)` per player. Poison tests prove it.
- Models (baselines, not trained ML):
  - Games: Elo (`elo_v1`, K=20, home edge 100, MOV multiplier, 25% season regression).
  - Players: season-average stat line with a ±1 std20 band. It falls back to the last 20 games when there are fewer than 5 season games.
- Append-only ledger. Live predictions are stored before tip-off, then graded after the game. Backfilled rows are kept in a separate file, `ledger.backfilled.json`, and labelled `origin: backfilled`. Every accuracy number is computed from the ledger into `accuracy.json`.
- 9 pytest tests pass: leakage, walk-forward Elo, append-only, idempotence, grading rules.
- Nightly workflow (`nightly.yml`, cron 09:00 UTC) tests, runs the pipeline, and commits `public/data` and `pipeline/cache`.
  - Manual dispatch, run 50150963153: success in 33 s total.
  - The pipeline itself took 0.9 s, or 4.6 s when new predictions were made.
- The first predictions were made 2026-12-17 and cover 15 upcoming games and 759 player lines (2026-12-17 and 2026-12-18). ESPN "Out" players are excluded. A re-run leaves the prediction file byte-identical.

## Measured numbers

### Phase 1 walk-forward backtest (baselines only, schema 1; superseded by Phase 1.5 above, kept for the record)
Window 2026-10-20 to 2026-12-16, 19,839 ledger rows, 3.4 s to run.

Games (Elo):
- Record 251 W - 145 L (63.4%).
- Brier 0.2344, against 0.25 for a coin flip.
- Always-home rate 0.5101.
- Margin MAE 11.616, against 12.461 for the mean baseline.
- Confidence bands: 50-60% was right 52.9%, 60-70% 64.7%, 70-80% 61.1%, 80-100% 73.0%.
- Calibration is overconfident. In the 0.7-0.9 bins the model predicted about 0.75-0.92, but the actual rate was 0.57-0.88.

Players (season-average baseline, tolerance pts 20%, reb 25%, ast 25%, floor 2):

| Stat | MAE | MAE of last-10 baseline | Win rate within tolerance |
|---|---|---|---|
| Points | 5.109 | 5.16 | 31.8% |
| Rebounds | 2.009 | 2.024 | 60.6% |
| Assists | 1.506 | 1.524 | 75.1% |

- The band covers about 65% of results.
- Voids: 338 per stat.
- The shipped model is the season-average baseline, so MAE against that baseline is identical by construction. There is no "beats baseline" claim to make until Phase 4.

### Live record
0-0-0. No live prediction has been graded yet. The first graded games will be 2026-12-17's, picked up by the next nightly run.

### Lighthouse (mobile, Lighthouse CLI 13.9.0, simulated throttling)
Run against a **local preview of the production build**, not a deployed URL.
- Performance 98, Accessibility 100, Best Practices 100, SEO 100.
- FCP 0.8 s, LCP 2.4 s, TBT 0 ms, CLS 0.
- Before I added the meta description and `robots.txt`, SEO was 83.
- The Chrome DevTools `lighthouse_audit` tool excludes performance, so I used the CLI.

### Sizes (Phase 1, before Phase 1.5; see the Phase 1.5 table for the current sizes)
- `public/data`: 3.8 MB, of which `ledger.backfilled.json` is 3.7 MB. Split by month in Phase 1.5.
- `public/brand/battle-banner.png`: 2.3 MB. Now a 186 KB WebP.
- `public/brand/wizard.png`: 179 KB.

## What is blocked

1. **Cloudflare Pages deploy. No live URL exists.**
   - Wrangler is not logged in, there are no `CLOUDFLARE_*` env vars, and `gh secret list` is empty.
   - The Deploy workflow "succeeded", but only by skipping. It does not count as a deploy.
   - To unblock, do one of these:
     - Add the GitHub secrets `CLOUDFLARE_API_TOKEN` (Pages edit permission) and `CLOUDFLARE_ACCOUNT_ID`, then re-run the Deploy workflow. It runs `wrangler pages deploy dist --project-name basketball-wizard-oracle`. The Pages project may need to be created first (`wrangler pages project create basketball-wizard-oracle`), because non-interactive CI may not create it.
     - Or connect the repo to Cloudflare Pages in the dashboard with build command `pnpm build` and output `dist`.
   - Unverified: the deploy workflow has never run past its secrets check, so `pnpm install --frozen-lockfile` and the wrangler step in CI are untested.
   - pnpm 12 added a `packageManagerDependencies` block to `pnpm-lock.yaml` after I pinned `packageManager`. It is committed. If CI install complains, regenerate the lockfile.
2. Nothing else is blocked.

## Caveats to keep honest
- **Labels are earned.** Elo and the season average are statistical baselines. The `statistical` model is regression, so call it a statistical model. Only the `mlp` model is a trained neural network. Do not call anything AI. LightGBM arrives in Phase 4.
- The game records and player win rates are backtest numbers. Label them "backtest" until the live ledger has real rows.
- The points percent tolerance of 20% is tight, which is why its secondary win rate is about 32%. The headline for points is now the 80% interval. Because grading happens at display time, changing `config/tolerances.json` regrades history without touching the ledger, so this is no longer a one-way door.
- Python is 3.14 locally but 3.12 in CI. Tests pass in both. Pin the local venv to 3.12 if results ever differ.
- ESPN is an unofficial API and can change. Every fetch has a 20 s timeout and 2 retries, and `meta.json` records errors and last-updated time.
- Headshots depend on cdn.nba.com images, which returned 200 in the check, with a silhouette fallback planned.

## Next step
1. Push master and run the nightly workflow once by hand. Record its wall time and confirm the torch CPU install and the 39 tests pass on Python 3.12. This is the one Phase 1.5 item I could not verify.
2. Unblock the Cloudflare deploy (above). SPEC.md says not to start a phase until the previous one is deployed and checked.
3. Then Phase 2: app shell, palette tokens in `tokens.css`, start screen with audio, Tonight page reading `public/data/*.json`, Versus page reading `versus.json` and `learning_curve.json`.
4. Restart Claude Code here, approve the project MCP server, and run `/mcp`.
