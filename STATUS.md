# STATUS: Phase 4 (and the Phases 0 to 3 record below)

Written 2026-12-18. Phase 5 has not been started. Live site: https://basketball-wizard-oracle.pages.dev

## Phase 4 summary (2026-12-18)

**Built, tested, merged, pushed and audited on the deployed site.** Oracle's Record (`/record`) and Versus over time (`/versus`), built from the existing data files with the shadcn chart (recharts) and 8bitcn components, theme tokens only. No LightGBM and no new models: Phase 4 here was the two pages, as briefed.

### What was built
- **Record page**: headline record per model for live and backfilled in two separate cards (W/L and a separate DNP count, per stat, from `accuracy.json`); filtered ledger view graded in the browser (filters: record, model, stat, team, date range, result; interval or percent toggle reading `accuracy.json.tolerances`, which is `config/tolerances.json` as built); all filters live in the URL and survive reload; only the needed monthly shards are fetched; no winner is named from a win rate and sub-100 samples say so. The brief named `ledger.backfilled.json`, which no longer exists (it was sharded in Phase 1.5): the page reads `ledger/index.json` and the shards.
- **Versus page**: who-is-ahead table with labels, rolling MAE and Brier per model with bands, gap to baseline with a paired band, learning curve with standard errors, calibration per model, methods panel.
- **Pipeline additions**: `pipeline/bands.py` (game-clustered bootstrap per rolling window, 2,000 resamples, fixed seed, common rows, per-model band and paired gap to the baseline) wired into `versus.json` under `bands`; `score()` now stores standard errors and a paired gap to the baseline; new `--learning-curve` flag re-runs only that file; one new limitation item (`rolling_windows`).
- The brief said "uncertainty bands from the game-clustered bootstrap". `versus.json` had none, so I generated them. The learning curve had no standard errors, so I re-ran it (19 s). **The re-run moved MLP numbers by up to 0.002 Brier** (not bit-for-bit repeatable), so the Phase 1.5/1.6 learning curve tables below are slightly out of date; the file is the truth.

### What it shows (all from the data files)
- Rolling gap to baseline, windows of at least 20 games (53 windows): MLP clear of zero and better on points in 51, rebounds 45, assists 38; statistical 16, 11, 4; game Brier 0 (MLP) and 1 (statistical; in that one window it was worse than Elo, not better). Overlapping windows, so not independent.
- Learning curve: every gap to the baseline within noise at every size.
- Calibration at 70 to 90%: before scaling 64.1% / 67.4% / 68.1% right (baseline / statistical / MLP), after 67.2% / 69.2% / 70.9%, against about 79% claimed.

### Checks
- **Tests**: 79 Python tests pass (4 new in `tests/test_bands.py`: band contains the point and is deterministic, identical models give zero gap and are within noise, a constant shift is clear of zero, the window rule matches the series). `scripts/check_record_lib.ts` passes: the browser's grading matches `accuracy.json` for 2 origins x 2 tolerance modes x 3 models x games and 3 stats plus DNP counts, URL state round trips, junk falls back to defaults. `tsc` clean, oxlint only the old warnings plus one fast refresh warning.
- **Console**: zero errors and warnings on `/record` and `/versus` at 390 and 1440 px (Playwright, production build), no horizontal overflow, UI filter clicks update the URL and a reload restores the view. Screenshots `docs/screenshots/p4-*`, reviewed. Fixes found by review: pixel font leaking into card bodies and tables, a long badge widening a whole card at 390 px (fixed with `min-w-0` and plain text), baseline colour clashing with the MLP, early windows with huge bands flattening the charts (windows under 20 games now not drawn), margin MAE shown to 4 places.
- **Lighthouse, local production build** (mobile, CLI, simulated throttling, headless): Record performance 70, 71, accessibility 100, best practices 100, LCP 4.2 s, CLS 0.001, TBT 600 to 650 ms. Versus performance 65 to 67, accessibility 100, best practices 100, LCP 4.3 s, CLS 0, TBT 750 to 880 ms. **These are lower than the Phase 3 table, but the untouched Tonight page measured 67 to 70 on the same machine in the same session (82 to 88 before), so most of the drop is the machine.** Before fixes: Record 47 to 53 (CLS 0.32 from a short skeleton), Versus 33 to 67 (all charts rendered at once; a Lighthouse run while the test suite was running scored 33, discarded). Fixes: tall loading skeletons, charts lazy loaded by viewport in a separate 110 KB gzip chunk. I did not chase the remaining main-thread time (style and layout of the pixel borders, React render).
- **Deployed (https://basketball-wizard-oracle.pages.dev, Pages deploy for the merge succeeded)**: Lighthouse mobile, `/record` performance 65 and 71 (the 65 run had TBT 2.4 s, a noisy run), accessibility 100, best practices 100, CLS 0, LCP 3.2 to 3.6 s; `/versus` performance 78 and 76, accessibility 100, best practices 100, CLS 0, LCP 3.0 s. Zero console errors or warnings on both pages at 390 and 1440 px on the deployed site, no horizontal overflow, 6 charts render on Versus. Deployed `versus.json` contains the bands. The Worker deploy workflow still fails on master (owner action, see Phase 3).
- Pushing needed `git -c credential.helper='!gh auth git-credential'`: plain `git push` hung on an interactive credential prompt in this shell.
- Not done: keyboard order and contrast beyond Lighthouse accessibility 100; the stale-file banner on these pages (an error shows an alert, but there is no "file is old" banner for `accuracy.json`/`versus.json` beyond printing the generated timestamp in the methods panel).

## Phase 3 summary (2026-12-18)

**Built and tested locally. Not fully deployed: one owner action is needed.**

### Blocked: the live Worker is not deployed (owner action, about 1 minute)
`deploy-worker.yml` authenticates with `CLOUDFLARE_WORKERS_API_TOKEN` and reaches the account, then stops with "You need to register a workers.dev subdomain". Picking a public account-wide subdomain name is your decision, so I did not choose one. Either:
1. Register it in the Cloudflare dashboard (Workers and Pages, then onboarding), or
2. `gh workflow run deploy-worker.yml -f subdomain=<your-name>` (registers it with the token, then deploys).
Then: take the Worker URL from the run summary (`https://basketball-wizard-oracle-live.<your-name>.workers.dev`), set it as the repository variable `LIVE_WORKER_URL` and as `VITE_LIVE_API` for the Pages build (or edit `src/lib/liveConfig.ts`), and push. The Worker also needs its KV namespace: `wrangler.toml` declares `LAST_GOOD` without an id and relies on wrangler's automatic provisioning on deploy. **That has not been exercised on Cloudflare**, so if the deploy complains about the KV binding or the token's KV permission, check the token scopes (Workers Scripts edit, Workers KV Storage edit). Until then the deployed Arena shows the offline state ("The live feed is not connected"), which is the correct honest state, and Tonight is unaffected.

### What works (verified)
- **Worker** (`worker/`): one Durable Object holds the cache, the 1 req/s queue, the backoff, the counters. Verified locally under `wrangler dev` against real ESPN: 24 simultaneous requests gave 4 upstream calls at 0.35 s, 1.27 s and 2.2 s (at least 1 s apart). `tsc` clean. CORS only for the origins in `SITE_ORIGINS` (an unlisted origin gets no CORS header). Bad ids and dates get 400 or 404.
- **Failure handling** (against a local mock upstream, not ESPN): a forced 429 gave one failed upstream call, then a 120 s backoff with zero further upstream calls while stale data was served from memory or KV; the kill switch (`LIVE_ENABLED=false`) answered 503 on every endpoint with zero upstream calls. A 403 takes the same path as a 429 in the code but was not run separately.
- **A real bug found by testing, fixed**: an idle Durable Object lost its memory, so a board with a 10 minute TTL was refetched every 30 s. Snapshots are now also kept in the object's own storage and reused if fresh.
- **The Arena** (`/arena`, also deep links skip the start screen): replayed a finished game through a mock that serves it as live. Polling held at about 15 s spacing, plays grew, the log followed the action, scrolling up paused it ("10 new, resume"), a forced upstream failure produced the stale banner while the rest of the page kept working, and an older relay copy no longer wipes newer plays (second bug found this way, fixed).
- **Shot chart**: ESPN sends `coordinate.x` and `.y` on shooting plays, so the chart is built. The rim position is estimated from data (a 25 ft three listed at (43, 19) sits 25.1 ft from (25, 1.5)).
- **Tests**: 75 Python tests pass (7 new for the win probability), `tsc` clean, `scripts/check_live_lib.ts` checks the TypeScript win probability against 8 golden cases from Python, plus play ratings and the projection. oxlint reports 5 React-compiler warnings on the new live hooks (refs read during render in `live.ts` and `CombatLog.tsx`, `Date.now` in a helper, setState in effects); they are warnings, not errors, and I did not refactor for them.

### Probe
- Script `scripts/live_probe.py` and workflow `.github/workflows/probe.yml` (`workflow_dispatch`; inputs `minutes`, `interval_s` (minimum 15), `game_id`, `worker_url`). It calls `/api/probe` on a fixed schedule (no catch-up bursts), logs HTTP status, client latency, staleness, backoff, and the newest play's lag at the Worker, and writes a CSV artifact and a job summary. It reports "200 with fresh data" separately from plain 200, and prints that the criterion is not evaluated if no live game was on the board.
- **5 minute smoke test: run locally, not on the deployed Worker** (it cannot be deployed yet). The same Worker code under `wrangler dev` on this machine, real ESPN upstream, every 15 s for 5 min: **20 of 20 HTTP 200, 20 of 20 fresh**, 0 stale, no backoff. Client latency p50 2.1 s, p95 2.3 s, which is mostly `wrangler dev` on Windows and says nothing about Cloudflare. 8 upstream requests in 5 min (1.6 a minute), higher than it should have been because the board was refetched every 30 s; that was the eviction bug above, fixed afterwards and not re-timed. **No live game was on the board, so this run says nothing about the 99% criterion.** Do not quote it as a live pass.
- **The 1 hour live probe is yours to trigger** during a live game (games tip about 7 to 10 pm ET): after the Worker is deployed and `LIVE_WORKER_URL` is set, run `gh workflow run probe.yml -f minutes=60` (optionally `-f game_id=<ESPN id>`), then read the job summary or download the `probe-csv` artifact. **The pass criterion (99% or more HTTP 200) is not claimed until that has run during a live game.** It costs 240 requests to the Worker and about 4 upstream requests a minute at most.

### Win probability evaluation (`public/data/live_eval.json`, README table)
200 past games from the backtest window, spread evenly across 2026-10-20 to 2026-12-17 (my first sample took the first 200 in order, which covered only four weeks; I caught that from the test dates and redid it). Fetched serially at at most 1 request per second, cached in `.pipeline-cache/live_eval` (not committed), derived per-minute states committed in `pipeline/cache/live_eval_states.json.gz`. 300 requests in all across both runs, all HTTP 200, no 429 or 403. 9 overtime games excluded, 191 used, sigma 2.68 fitted on the first 114, **scored on the last 77**. Overall Brier 0.189 live vs 0.269 pre-game only vs **0.178 with no prior**. By game time: 0.257 (0 to 6 min) falling to 0.073 (42 to 48). The model beats the pre-game number clearly once the game is under way. **It does not beat the same model without the pre-game prior on this sample**, and the pre-game number itself was worse than a coin flip on the test window (0.269; 0.213 on the training games). That is reported on the page and in the README, not hidden. Full limits are in the README.

### Projections
Heuristic, labeled in the UI, README and `limitations.json`. Not evaluated. Minutes are the last-10 average (the frozen pre-game record has no minutes forecast, and I did not alter frozen records).

### Metrics: what I could and could not record
- **Requests per hour**: the Worker keeps them (`/api/status`, 72 hours). Local runs only so far: 24 requests in, 4 upstream, 0.80 cache hit rate in the burst test. **No deployed numbers exist.**
- **Delay from a play to the screen**: ESPN does send a wall-clock `wallclock` on every play, so it is measurable. The page computes it per new play (median and 95th percentile under "Feed health") and the probe logs the Worker's share of it. **Not measured**, because there was no live game after the code existed, and a replayed final game gives meaningless values. Measure it in the first live game after deploy.
- **Cache hit rate in production**: not measured.

### Lighthouse (mobile, CLI 13.9, simulated throttling, local production build; the start screen is no longer the only page measured)
| Page | Performance | Accessibility | Best practices | LCP | CLS |
|---|---|---|---|---|---|
| Tonight (`/tonight`), first run after fixes | 82 | 100 | 100 | 3.8 s | 0.162 |
| Tonight, second run | 88 | 100 | 100 | 3.8 s | 0.001 |
| Arena (replay game), first run | 74 | 100 | 100 | 5.0 s | 0.179 |
| Arena, second run | 85 | 100 | 100 | 4.4 s | 0.001 |
Before two fixes: Tonight 65 to 66 and Arena 68 to 72, accessibility 96 and 97, CLS 0.4 to 1.0. The causes were a footer that jumped as content arrived (main now reserves a screen of height) and a logo link with no accessible name on mobile. The LCP is a text block that appears after a data fetch, so the score is bounded by the fetch chain; the first-run CLS 0.16 is the skeleton swapping for cards. **The deployed URL is audited below only if the deploy section says so.**

### Page checks
- Zero console errors and warnings on all 6 routes at 390 and 1440 px (Playwright, production build), no horizontal overflow. Screenshots in `docs/screenshots/` (`p3-*`), reviewed. Fixes from review: pixel font leaking into tab bodies, clipped pixel borders and a wide tab bar at 390 px, unreadable selected rail button, banner preload warning on deep links.
- **Failure case on purpose**: the feed was forced to fail (mock returns 429). Stale banners appeared for the board and the game, the last good data stayed, the nav, Tonight and the other pages worked.
- Not done: keyboard focus order was not audited beyond Lighthouse accessibility 100 (the log is focusable and scrollable by keyboard, the rail and tabs are buttons). Reduced motion: the Arena has no animation of its own. Contrast beyond Lighthouse was not measured.

### Deploy (merged to master and pushed, 2026-12-18)
- **Pages deploy succeeded** for the merge. **Deploy live Worker failed on master for the reason above (no workers.dev subdomain)**, so the Worker is not live. Master's Actions list will show that failure until the subdomain exists.
- **Lighthouse on the deployed URL** (mobile, CLI, simulated throttling; `/tonight` and `/arena`, not the start screen): Tonight performance 85 and 94, accessibility 100, best practices 100, LCP 3.2 and 3.0 s, CLS 0.162 then 0.001. Arena performance 95 and 95, accessibility 100, LCP 2.9 s, CLS 0.001. **The deployed Arena is the offline state with no feed**, so its 95 does not describe the page with live data (the local replay measured 74 to 85).
- Deployed pages: zero console errors or warnings at 390 and 1440 px, Tonight renders 12 game cards, the Arena says "The live feed is not connected" and the rest of the site works (`docs/screenshots/deployed-arena-*.png`).

## Summary
- **Phase 2 is done**: model fixes (injury scale, clustered bootstrap, calibration), app shell, start screen with audio, the Tonight page, lazy loading, Lighthouse recorded.
- **Deploy works.** The site is live on Cloudflare Pages. `deploy.yml` runs on every push to master (and after the nightly run). It no longer skips: the earlier 55 s run did a real install, build and `wrangler pages deploy`. The earlier "blocked on Cloudflare credentials" notes are removed.
- The lock path that actually freezes predictions has still not run in Actions with a due game (see Next step). It now also applies calibration, so that is a second untested piece on the live path.
- Only the **start screen** was measured by Lighthouse (the Tonight page sits behind the session gate). See below.

## Phase 2 (2026-12-18)

### A. Model fixes
1. **Injury scale.** The official report's five statuses are collapsed onto ESPN's two (`out`; probable, questionable, doubtful and day-to-day become `day-to-day`) in `injury_hist.hist_game_states`, so training, the backtest and live runs see the same variable. Ablation re-run (397 s). The change was immaterial: statistical points -0.051 before and after, MLP points -0.090 before and -0.091 after, game Brier +0.0021/+0.0024 before and +0.0023/+0.0025 after. The window now has 399 games (a nightly run added 3), which moved the baselines by a few thousandths.
2. **Game-clustered bootstrap** replaces the independent-lines standard errors in the ablation (whole games resampled, 4,000 resamples, 95% percentile interval, verdict "within noise" unless it excludes 0). Bootstrap SEs were 1.02 to 1.13 times the old ones, so every verdict kept its label. All six player-line gains for the two learned models exclude 0. **The weakest is statistical rebounds: -0.0066, interval -0.0131 to -0.0003**, which only just clears zero. Game Brier, log loss and margin stay within noise. The model comparison in `versus.json` still uses independent paired SEs, and `limitations.json` says so with the measured ratio.
3. **Calibration.** Platt scaling, fitted walk-forward: for a game on date D the fit uses raw out-of-sample probabilities for games before D only (a burn-in 2026-01-01 to 2026-09-30, then the window itself as it unfolds). Platt was chosen up front for sample size, and isotonic is reported for comparison only. Raw burn-in probabilities are cached in `pipeline/cache/calib_hist.csv.gz` (24 KB). Live lock runs fit on that history plus finished live games. Ledger versions now read `logit_v1+platt` etc. Prediction records keep the raw value (`home_win_prob_raw`). Old stored predictions are untouched.
   Reliability of the picked side at confidence 0.7 to 0.9 (about 79% claimed), won before and after:

| Model | Before | After | Brier change (95%) |
|---|---|---|---|
| Baseline (Elo) | 64.1% of 170 | 67.2% of 186 | -0.0081 (-0.0160, -0.0005) improved |
| Statistical | 67.4% of 187 | 69.2% of 185 | -0.0005 (-0.0017, +0.0007) within noise |
| MLP | 68.1% of 191 | 70.9% of 175 | -0.0026 (-0.0048, -0.0005) improved |

   **Reduced by 2 to 3 points, not fixed.** The 0.8 to 0.9 band improved most for Elo (68.0% to 74.4%). This is stated in `limitations.json` (item `calibration`), not hidden. Per-bin tables for every model are in `public/data/calibration.json`.
   Consequence: with calibration the Elo baseline has the best game Brier (0.2265 vs 0.2286 statistical, 0.2278 MLP), within noise. Still no model beats Elo on games.
4. New tests: 4 (calibration never sees the scored period, Platt shrinks and passes small samples through, five-to-two status map, clustered bootstrap is wider with correlated lines). **68 tests pass** locally (253 s).
5. Backtest rebuild took 1,347 s locally (MLP 370 s), including the one-time burn-in.

### B. UI
- **Stack**: components from the 8bitcn registry through the shadcn MCP (card, badge, collapsible, progress, skeleton, alert, table, toggle, empty and a few spare). Theme only in `src/styles/tokens.css` (palette from CLAUDE.md, Press Start 2P for headings and numbers, Inter for tables and text, both self-hosted). No hand written component CSS: layout is Tailwind utilities, keyframes live in the tokens file. A small history API router, no router library.
- **Shell**: wizard logo, nav (Tonight, The Arena, Heroes, Oracle's Record, Trials, Duel), mute toggle, footer with a Known limitations summary read from `limitations.json` and a README link. Only Tonight is built, the rest are tidy "coming soon" pages.
- **Start screen**: battle banner with slow drift, embers and a rare lightning flash (all off under reduced motion), a real progress bar (banner, logo, limitations, entities and the last 8 prediction days, each counted when it settles, failures still count so it never sticks), ENTER enabled when loading ends. Music starts only on the click. `public/audio/theme.mp3` **does not exist**, because I did not have a licensed track, so the page continues silently. `public/audio/LICENSES.md` records that. Mute is remembered in `localStorage` in try/catch. It is skipped for the rest of the session once entered.
- **Tonight**: date timeline (the schedule's days, past 3 and next 7 around today in New York), game cards with teams, local tipoff, headline statistical-model win probability, "Locked at HH:MM" or "Preliminary, not yet locked" or "Awaiting lock", details with the statistical, Elo and MLP side by side, and expandable player lines (points, rebounds, assists with the 80% interval, injury badge, DNP badge on finished games from the live ledger shard). Headshots hotlink ESPN with lazy loading and a pixel silhouette on error. Empty, loading and error states exist for the schedule, the predictions and the DNP lookup. A stale banner appears if the schedule is over 30 hours old.
- **Record strip**: the Tonight page shows the headline model's live record and the backfilled backtest record **side by side and labeled** (live 2 to 1 over 3 games, "under 100, no verdict"). No winner is named anywhere.
- **Headshot URL**: `https://a.espncdn.com/i/headshots/nba/players/full/{espn id}.png`. Player ids are ESPN ids, so no matching is needed. Nothing is downloaded or committed.

### Checks run
- **Console**: zero errors and zero warnings on all 6 routes at 390 and 1440 px, on a production build, including the start screen. (A run with my own request blocking shows the expected blocked-request errors, which is what the error state test needs.)
- **Screenshots** at 390 and 1440 px of every page are in `docs/screenshots/` and were reviewed. Fixes found that way: nav clipped on mobile, pixel font leaking into card bodies, player table clipped by the card, three-column grid too narrow for the table.
- **Error and empty states**: schedule blocked shows the alert with "Try again"; predictions blocked shows "No prophecy file" and cards without probabilities.
- **Reduced motion**: with `prefers-reduced-motion`, no embers and no drift. **Mute** persisted in `localStorage` and survived reload. **Session skip** works (reload after ENTER goes straight to Tonight).
- **Not done**: keyboard and contrast were not audited by a tool beyond Lighthouse accessibility 100. Audio itself was not heard (no track). The live "stale banner" is for the schedule file only, since there is no live feed until Phase 3.

### Lighthouse (mobile, CLI, simulated throttling, local production build)
Start screen only, 3 runs after the preload fix: **performance 92, 90, 92. Accessibility 100.** FCP 1.0 s, LCP 3.2 s (the wizard image, 179 KB), TBT 120 to 190 ms, CLS 0. Before the preload and fetch priority fixes: 86 to 89, LCP 3.7 s. Best practices 100 and SEO 100 in the first run. The deployed URL was not audited separately.
- Initial JavaScript 316 KB raw, **105 KB gzip**. The Tonight page is a lazy chunk, 31 KB raw, 11 KB gzip. CSS 79 KB raw, 22 KB gzip.

## Phase 1.6: injuries, lock time, DNP (2026-12-17)

### Headline result
**The injury features help player stat lines a little and do nothing for games.** Same walk-forward backtest (2026-10-20 to 2026-12-16, 396 games, 6,143 player lines per stat) with and without them, for all three contenders (`public/data/ablation.json`). Difference is with minus without, so negative means better.

| Model | Metric | Without | With | Diff (paired SE) | Verdict |
|---|---|---|---|---|---|
| Statistical | Game Brier | 0.2271 | 0.2292 | +0.0021 (0.0023) | within noise |
| Statistical | Game log loss | 0.6477 | 0.6528 | +0.0051 (0.0057) | within noise |
| Statistical | Margin MAE | 11.710 | 11.638 | -0.073 (0.106) | within noise |
| Statistical | Points / Reb / Ast MAE | 5.075 / 1.990 / 1.509 | 5.024 / 1.984 / 1.498 | -0.051 (0.011) / -0.0064 (0.0029) / -0.0106 (0.0024) | helped (1.0 / 0.3 / 0.7%) |
| MLP | Game Brier | 0.2282 | 0.2305 | +0.0024 (0.0023) | within noise |
| MLP | Game log loss | 0.6511 | 0.6587 | +0.0076 (0.0063) | within noise |
| MLP | Margin MAE | 11.743 | 11.626 | -0.117 (0.113) | within noise |
| MLP | Points / Reb / Ast MAE | 5.051 / 1.970 / 1.478 | 4.961 / 1.955 / 1.466 | -0.090 (0.012) / -0.0143 (0.0035) / -0.0116 (0.0027) | helped (1.8 / 0.7 / 0.8%) |
| Baseline | everything | unchanged | unchanged | 0 | takes no injury features |

- On games the learned models got slightly worse on Brier and log loss, inside the noise. I **left the features on for games**. Switching them off because of this result would be tuning on the window I score on. Decide it on new data.
- Player-line standard errors treat lines as independent, but lines from one game are correlated, so they are probably too small. The player gains are 3.9 to 7.5 SE, so they probably survive, but that is not proven.
- The injury features are a real but small gain (1 to 2% on points). They do not change who leads.
- Timing: the walk-forward with injury features took 219.5 s for all three models. **The timer for the arm without them read 17,382 s, which is not a compute time.** The machine's clock jumped or the machine slept during that arm. I removed that number from `ablation.json` and the metrics were unaffected.

### New backtest table (with injury features on, now the stored backfilled ledger)
| Metric (lower is better) | Baseline | Statistical | MLP | Verdict |
|---|---|---|---|---|
| Game Brier (n=396) | 0.2344 | **0.2292** | 0.2305 | within noise (1.1 SE) |
| Game log loss | 0.6655 | **0.6528** | 0.6587 | within noise |
| Margin MAE | **11.616** | 11.638 | 11.626 | within noise |
| Points MAE (n=6,143) | 5.109 | 5.024 | **4.961** | MLP leading (4.5 SE over statistical, 7.0 over baseline) |
| Rebounds MAE | 2.009 | 1.984 | **1.955** | MLP leading (4.3 and 7.0 SE) |
| Assists MAE | 1.506 | 1.498 | **1.466** | MLP leading (6.0 and 6.5 SE) |

- Pick rate: 63.4% baseline, 62.6% statistical, 63.1% MLP (informational). Brier skill against the baseline: statistical +2.2%, MLP +1.7%.
- 80% interval coverage, pts / reb / ast: baseline 0.772 / 0.774 / 0.780, statistical 0.788 / 0.805 / 0.819, MLP 0.806 / 0.814 / 0.834.
- This changes the Phase 1.5 headline for players: the MLP now leads on points as well as rebounds and assists. For games the conclusion is unchanged, nothing clearly beats Elo.
- The learning curve was regenerated with injury features. The MLP's player MAE still improves slowly with more data (pts 4.877 at 1 month to 4.835 at 8). Game Brier still does not improve with more data (statistical 0.246 to 0.255, MLP 0.247 to 0.255, baseline 0.2593). 199 test games, so the standard error is about 0.01.

### What was built
- **Injury logging** (`pipeline/injuries.py`): ESPN `/injuries`, normalized to player id, team id, status and fetch time. No commentary text is stored. Delta log plus a snapshot list, 774 B plus 73 B after the first real runs. ESPN has only Out and Day-To-Day.
- **History backfill** (`pipeline/injury_hist.py`): the NBA official report as compiled by SportsDataverse (CC BY 4.0 on the compilation), reduced to the last report at or before the nominal lock per game and team. Covers 97.8% of cached game-teams. Name matching to ESPN ids: 96.6% of listed rows (15,577 of 16,119). Listed Out players played in 0.1% of cases, which supports the status mapping. Sizes: about 75 KB and 20 KB. Source terms are in `DATA_SOURCES.md`.
- **Lock runs**: `--lock-check` (cheap, logs injuries, says if a game is due) and `--lock` (trains, freezes predictions with the real `lock_at`). Window: tipoff in more than 15 and at most 125 minutes. Workflow `lock.yml` runs every 30 minutes, 15:00 to 02:59 UTC, October to June, and installs PyTorch only when a game is due. The nightly run no longer makes predictions.
- **Ledger schema 3**: adds `status`, `lock_at`, `inj_status`, `inj_out_share`. Schema 2 files are padded on read. Backfilled rows carry `lock_at` null.
- **DNP voiding**: status "dnp" for 0 minutes or no box score. Excluded from every record and error metric, counted separately: `dnp_player_games` per model, `n_dnp_player_games` on common rows. 338 player-games in the backtest, 3 live. A limited-minutes player is graded.
- **`limitations.json`**: built from the ledger aggregates, so the sizes are never hand typed. README written with the required sections and screenshots.
- **Tests**: 64 pass (about 68 s locally, 56 s in CI). 25 are new: injury lookups never read after the lock, sources are never blended, features ignore the future, both learned models get identical features, dnp rules, lock window, store_fresh never replaces, limitations numbers.

### GitHub Actions usage (private repo)
Measured on 2026-12-18:

| Job | Wall time | Billed |
|---|---|---|
| Nightly (tests, pipeline, commit) | 1 min 51 s | 2 min |
| Lock, idle path (no game due) | 32 s | 1 min |
| Lock, due path (adds CPU torch install and a predict) | **not measured**, estimated 1.5 to 2 min | 2 min |

Estimate for a 30 day month in season (assumptions stated, not measured): 24 idle checks a day at 1 min is about 720 min. Due runs: if up to 6 a day, at most about 360 min. Nightly about 60 min. **Total about 1,100 min at most**, against 2,000 free minutes on the GitHub Free plan for private repos. I did not verify the plan limit on this account (Settings, Billing), so check it. A late or skipped schedule does not change the count, it lowers it. If the repo were public, minutes would not be limited. Idle lock runs stop in July to September. To cut the idle share, narrow the cron hours or run hourly.

### Blocked or not done
- **Lock path in Actions**: not yet exercised with a real due game. The simulated end to end run locally froze 2 games in 14.6 s. First real check: the next game evening's lock runs. Look at `public/data/lock_runs.json`.
- **NBA terms for the injury report**: unresolved (nba.com returned 403 to automated fetches). Raw reports are not committed.
- **Live record**: 3 games, 135 player lines, all made by the old nightly flow (schema 2, no `lock_at`, no injury state). Under the 100 needed to claim anything. 26 games in the last 3 days started without a stored prediction, because the lock runs only began now.
- **Scale mismatch**: fixed in Phase 2 (both on two levels). The sources can still disagree.
- **Late scratches and in-game injuries** are invisible to a frozen prediction. See `limitations.json`.
- The UI shows locks, injury badges and DNP since Phase 2. `src/lib/grading.ts` already voids rows with no actual, so DNP rows need no change there.

## Phase 1.5: model vs model (2026-12-17)

> Measured **without injury features**. Phase 1.6 above has the current backtest table, which replaces the headline, the calibration bands and the learning curve below. The Phase 1.5 sections are kept as the record of that measurement.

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

Nothing external. The Cloudflare deploy that was blocked in Phase 0 is working (see Summary).

## Caveats to keep honest
- **Labels are earned.** Elo and the season average are statistical baselines. The `statistical` model is regression, so call it a statistical model. Only the `mlp` model is a trained neural network. Do not call anything AI. LightGBM arrives in Phase 4.
- The game records and player win rates are backtest numbers. Label them "backtest" until the live ledger has real rows.
- The points percent tolerance of 20% is tight, which is why its secondary win rate is about 32%. The headline for points is now the 80% interval. Because grading happens at display time, changing `config/tolerances.json` regrades history without touching the ledger, so this is no longer a one-way door.
- Python is 3.14 locally but 3.12 in CI. Tests pass in both. Pin the local venv to 3.12 if results ever differ.
- ESPN is an unofficial API and can change. Every fetch has a 20 s timeout and 2 retries, and `meta.json` records errors and last-updated time.
- Headshots depend on cdn.nba.com images, which returned 200 in the check, with a silhouette fallback planned.

## Next step
1. Watch the first real lock runs on the next game evening. Confirm `public/data/lock_runs.json` gets entries, that records have `lock_at` 15 to 125 minutes before tipoff, that they carry `home_win_prob_raw` and a `calibration` block, and record the due-path wall time. Then replace the estimate in the Actions usage table, and check the plan's minute limit under Settings, Billing.
2. Add a licensed `public/audio/theme.mp3` and record it in `public/audio/LICENSES.md`.
3. Phase 3 follow-ups: register the workers.dev subdomain, deploy the Worker, run the 1 hour probe in a live game, measure play-to-screen delay and the cache hit rate, then update the README results.
4. Phase 5 (Hero pages). LightGBM and evaluated live projections were not part of this Phase 4 (pages only); decide whether they still belong in the plan.
