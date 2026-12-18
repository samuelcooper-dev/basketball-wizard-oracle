# Basketball Wizard: The Oracle. Build Spec

## One line
A free dark fantasy NBA site where a trained model predicts tonight's games and player stat lines, shows live games with live predictions, publishes its own win/loss record, and lets friends duel it.

## Scope
Purely predictions and analytics: model predictions, a public record of right and wrong, live scores, live stats, shot charts, and live predictions. No film study and no manual logging. Only two image files carry over from the old Basketball Wizard project (the wizard dunk logo and the battle banner). No code or CSS carries over. This is a new repo.

## UI approach
- Components come from shadcn and the 8bitcn registry through the shadcn MCP. This replaces hand written CSS.
- One tokens file defines the theme. Changing the look means changing tokens.
- Chrome DevTools MCP is the debugging tool for layout and style problems. Playwright MCP is the audit tool.

## Day-one verification (do this before building anything)
All NBA sources here are unofficial and unverified. First task for Claude Code: write `scripts/check_sources.py` that hits each source from your machine and from a GitHub Actions run, and reports status, latency, and sample fields.
1. `nba_api` (stats.nba.com). Often blocks cloud and CI IPs. If blocked in Actions, run the pipeline from your own machine on a schedule, or switch to source 2 for box scores.
2. `cdn.nba.com/static/json/liveData/` (scoreboard, boxscore, playbyplay). Check CORS from a browser.
3. ESPN site API (unofficial scoreboard and summary endpoints). Fallback for schedule and live scores.
4. balldontlie free tier. Rate limited, reliable, good last resort.
5. Headshots: `cdn.nba.com/headshots/nba/latest/1040x760/{personId}.png`. Hotlinking an unofficial path, so add a pixel silhouette fallback.
Decide the source chain from the results, then write it into this file. Credit the data sources in the site footer. Keep the site non-commercial.

### Source check results (2026-12-17, `scripts/check_sources.py`)
Raw reports: `scripts/source_report.local.json` (Windows, home IP) and `scripts/source_report.actions.json` (GitHub Actions, ubuntu-latest, run 50148266726).

| Source | Local | GitHub Actions | Notes |
|---|---|---|---|
| `nba_api` / stats.nba.com `LeagueGameLog` | OK, 4.1s, 2460 rows | **BLOCKED**, read timeout at 20s | Matches the spec warning. Usable only from a local machine. |
| `cdn.nba.com` liveData scoreboard | **403** | **403** | 403 for every header combination tried (UA variants, Referer, Origin), for historical game ids, and from a real Chromium browser. Blocked at the host, not a header problem. |
| `cdn.nba.com` staticData `scheduleLeagueV2` | **403** | **403** | Same. |
| `cdn.nba.com` boxscore / playbyplay | not testable (no game id), 403 on historical id | not tested | Treat as blocked. |
| ESPN site API scoreboard | OK, 0.9s, CORS `*` | OK, 0.19s | Games, scores, status by date. |
| ESPN site API summary | OK, 0.9s, CORS `*` | OK, 0.12s | Player box score, play-by-play, injuries. |
| balldontlie | 401 | 401 | A key is now required even on the free tier. Not used unless a free key is added as a secret. |
| `cdn.nba.com/headshots/...` | OK, 200 | OK, 200 | Image tags do not need CORS. Keep the pixel silhouette fallback. |

### Decided source chain
- **Pipeline (Actions): ESPN only.** Schedule, final scores, player box scores and injuries all come from the ESPN site API. It is the only source that works from both machines.
- **Live (Worker, Phase 3): ESPN summary** (play-by-play and live box score). ESPN sends CORS `*`, so the browser could call it directly as a fallback if the Worker is down. Worker egress still has to be tested in Phase 3.
- **Not used:** `cdn.nba.com` liveData and staticData, and stats.nba.com in CI. `nba_api` is kept only for its bundled offline static player list, which maps player names to NBA person ids for headshots in Phase 5.
- **Headshots:** `cdn.nba.com/headshots` with the silhouette fallback. ESPN player ids are not NBA person ids, so Phase 5 must match by name and fall back cleanly.
- Single id space: everything in `public/data/` is keyed by ESPN ids so schedule, ledger and live data agree.

## Architecture
```
GitHub Actions (nightly)         Cloudflare Worker (live)        Supabase (free)
  pull data -> features             proxy live feeds                picks, reactions, guild
  train / score models              10s edge cache                  (RLS on)
  update ledger                          |                               |
  write public/data/*.json               v                               v
            \                       Browser (Cloudflare Pages)  <--------/
             \---- static JSON ---> React app: Arena, Prophecies, Heroes, Duel
```
No always-on server. Everything is static files plus one stateless Worker.

## Data contracts (JSON in `public/data/`)
- `schedule.json`: games for the next 7 days and last 3, with ids, teams, tipoff.
- `predictions/{date}.json`: per game win probability and margin; per player points, rebounds, assists with a low/high band.
- `ledger.json`: every prediction ever made, with actual result, tolerance, and win or loss. Append only.
- `accuracy.json`: aggregates computed from the ledger (record, MAE, Brier, calibration bins, vs baseline).
- `players/{id}.json`: season averages, game log, zone shooting, tendencies, last 10 form.
- `awards.json`: MVP, Most Improved, Sixth Man race with scores and history.
- `lineups.json`: five-man units with minutes and net rating (minimum minutes filter).

## The prediction engine
1. Baselines first. Season average and last 10 average. Every model must beat these or it does not ship.
2. Features: rolling form (3, 5, 10), minutes trend, opponent defense rating and pace, home or away, rest days, back to back, usage, injuries if a free source exists.
3. Models: LightGBM per stat (points, rebounds, assists) plus team win probability and margin. Then a small PyTorch MLP on the same features, compared head to head and shown on the Oracle's Record page. Gradient boosting usually wins on tabular data. Showing both honestly is the point.
4. Backtest walk forward by date. No leakage: features only from games before the prediction date. Save the backtest as the first rows of the ledger, marked `backfilled`, and never mix those into the live record.
5. Win or loss rule: tolerance is applied at display time, never stored in the ledger. `config/tolerances.json` supports two modes per stat: `"interval"` (win if the actual falls inside the model's 80 percent prediction interval, so the record doubles as a calibration test) and `"percent"` (win if within X percent of the prediction, with an absolute floor so low numbers are not impossible). The headline record uses `"interval"`. The percent record is shown as secondary. Game picks: win if the picked side wins. Show the record by stat, by team, and by confidence band.
6. Awards: ranking model trained on past award voting shares from historical stats (MVP, Most Improved, Sixth Man). Output a score and probability for the top 10, refreshed nightly.
7. Lineups: net rating per five-man unit from play-by-play with minutes filters. Show best and worst with sample size.

## Model vs model (Phase 1.5)
Three contenders predict every game and every player line on identical inputs:
1. Baseline: season average (players), Elo (games).
2. Statistical model: calibrated logistic regression (games); players predicted as minutes times per-minute rate with a Poisson or negative binomial regression and shrinkage toward the league average for low-minute players.
3. Neural network: small PyTorch MLP on the same features, outputting a mean and a spread.

Fairness rules:
- Same features, same training cutoff, same prediction timestamp for every model.
- Ledger rows carry model and model_version, one row per model per prediction. Store raw prediction, interval, and actual.
- Retrain all models nightly with the same cutoff. Never score a prediction with a model trained after the game date.

The Versus page (inside Oracle's Record) reads JSON for:
- Cumulative and rolling 14 day record per model, per stat.
- Error vs baseline over time (skill score), one line per model.
- Calibration chart per model.
- A "who is ahead" summary with sample size. No winner claims under 100 graded predictions.
- Learning curve: error on a fixed test set vs training size, per model.
If the neural network never beats the statistical model, report that honestly.

## Lock time, injuries and DNP voiding (Phase 1.6)
Decision: predictions are frozen at a lock time (about 90 minutes before tipoff) using the latest injury status. The ledger stores the lock timestamp and the injury inputs used. Players who record 0 minutes get status "dnp". DNP rows are voided: excluded from wins, losses, MAE, and the headline record, and shown as a separate count.

- Injury data is stored as normalized status rows only (player id, team id, status, fetched_at). No commentary text from any source is stored or republished.
- Injury features use point-in-time data: the last report before the lock, never anything from after the game.
- Players who play limited minutes are not voided. Only 0 minutes is a DNP.

## Live predictions
- **Live win probability**: logistic model on score margin, time remaining, possession if available, and the pre-game probability. Update on each poll. Chart it as a line.
- **Live player projection**: blend the pre-game prediction with the current per-minute rate, weighted by minutes played, so early projections stay near the prior and late ones follow the game. Show `predicted 24, pace 29` per player, with the band.
- When a game goes final, write the result into the ledger from the final box score.

## Live data plan (rate limit safe)
Written in Phase 3. The Phase 3 brief referred to a section with this name that was not in the file, so the rules from the brief are recorded here and the Worker implements them.
- Never burst. At most 1 upstream request per second overall, enforced by one Durable Object queue (`worker/src/index.ts`), not per isolate.
- A given game (or board) is fetched upstream no more than once every 15 s. Snapshots live in the Worker with a 15 s TTL (60 s at halftime and before tipoff, 30 s in timeouts, 10 min once final), shared by every viewer.
- A game summary is fetched only when a viewer asks for it. Nothing runs in the background.
- 429 and 403 start an exponential backoff (2, 4, 8, 16 minutes, capped at 30) with zero upstream calls while it lasts. Other failures back off from 30 s to 5 min. No header rotation, no proxies, no retry tricks.
- On any failure serve the last good copy marked stale (memory, then KV). The page shows a stale banner and keeps the data.
- KV holds only a last-good copy, written at most every 2 minutes per key.
- Kill switch: `LIVE_ENABLED = "false"` in `worker/wrangler.toml`, then redeploy. The Worker answers 503 and makes no upstream call.
- Request counts per hour are kept and served at `/api/status`.
- Clients poll no faster than every 15 s, back off 15, 30, 60, 120 s after failures, pause while the tab is hidden, and stop when the game is not live.
- CORS is limited to the site origin. Historical evaluation fetches follow the same rules (serialized, at most 1 per second, cached on disk, hard stop on 429 or 403).

## The Arena (live)
- Scoreboard with clear leading and trailing state, quarter and clock, and a game rail you can scroll by date.
- Play-by-play feed styled as a combat log, auto scroll with pause on scroll up. Rate each play (dunk, clutch shot, and-one, steal, block) with a simple rule based score and highlight the big ones.
- Per play shot chart dot and a live shot chart for the game.
- Polling every 10 to 15 seconds through the Worker. Show "updated Ns ago". If a poll fails, keep the last data and show a stale banner.

## Pages
1. **Start screen**: pixel loading bar while data preloads, then the ENTER button. Music starts on click (browsers require the gesture). Battle banner as a slow parallax background with lightning flicker and embers. Mute toggle always visible, choice remembered. Reduced motion respected.
2. **Tonight**: games, predictions, confidence, the timeline scroller.
3. **The Arena**: live game page above.
4. **Heroes**: search and team filter. Hero page is a character sheet: headshot, RPG attributes derived from real percentile stats, game log, zone hot map, tendencies, and the model's next game prediction.
5. **Oracle's Record**: public accuracy. Record, MAE vs baseline, calibration chart, LightGBM vs MLP, last 50 results.
6. **Trials**: award races with trend lines.
7. **Lineups**: five-man units.
8. **The Duel**: friends pick a stat line or winner before tipoff, the model has its pick, leaderboard of friends vs the model. Supabase for picks, magic link or simple nickname login. Lock picks at tipoff server side.

## Build order (aim for one day, cut from the bottom)
| Phase | Deliver | Done when |
|---|---|---|
| 0 | Repo, scaffold, shadcn init, MCPs, 8bitcn check, source check, deploy hello world | Live URL exists, `/mcp` shows playwright, shadcn, chrome-devtools connected |
| 1 | Pipeline: schedule, box scores, features, baseline predictions, ledger | `ledger.json` fills nightly in Actions |
| 1.5 | Statistical model, MLP challenger, ledger redesign, Versus data | Backtest numbers for all three contenders in STATUS.md |
| 1.6 | Injury logging, lock time, DNP voiding, injury features | Ablation shows effect with and without injury features |
| 2 | App shell, theme, start screen with audio, Tonight page | Friends can open the link and see tonight |
| 3 | Worker plus The Arena with live scores and play-by-play | A real live game updates on screen |
| 4 | LightGBM models, Oracle's Record, live projections | Models beat baseline on backtest, shown on the page |
| 5 | Hero pages with shot hot zones | Any player page loads with a headshot or fallback |
| 6 | The Duel | Two friends can play against the model |
| Stretch | MLP comparison, Trials, Lineups | After everything above is stable |

Do not start a phase until the previous one is deployed and checked with Playwright. When assigned a phase range, stop at its end and write STATUS.md.

## MCP setup (free only)
- **Playwright MCP**: drive and audit the running app. Standing instruction: after every UI change, load the page, screenshot at 390 and 1440 wide, check the console, and fix before reporting done.
- **shadcn MCP (official)**: `pnpm dlx shadcn@latest mcp init --client claude`, run after the shadcn project is initialized. Install components from the registry, restyle only through tokens.
- **8bitcn registry** (retro pixel components on shadcn): `pnpm dlx shadcn@latest add @8bitcn/<component>`. Confirm this works in Phase 0. If a component is missing, use the standard shadcn component and apply tokens.
- **Chrome DevTools MCP (Google)**: `claude mcp add chrome-devtools --scope user npx chrome-devtools-mcp@latest`. Needs Chrome stable and Node 20.19 or newer. Use for computed style, layout, console, network, and performance traces. It sends Google usage statistics, so never open pages with private data in it.
- **Context7** (optional): current docs for React, Tailwind, Motion, Cloudflare Workers, Supabase.
- GitHub through the `gh` CLI, not a separate MCP.
Skip any MCP that needs a paid plan.

## Audio and art rules
- Music: OpenGameArt, Pixabay, or Kevin MacLeod (CC-BY, credit him). Record title, author, source URL, license in `public/audio/LICENSES.md`.
- Fonts: Press Start 2P and VT323 are open licensed on Google Fonts. Self host them.
- New art stays original. Do not imitate specific commercial games.

## Metrics to capture (these become resume bullets)
Record each as you go, with the date.
- Model MAE vs the season average baseline, per stat, on the walk forward backtest.
- Live ledger record after N days (wins, losses, rate).
- LightGBM vs MLP result.
- MAE (players), Brier and calibration (games) for baseline, statistical model, and MLP.
- Learning curve results: error on a fixed test set vs training size, per model.
- Who is ahead and by how much, with sample size.
- Live update latency (Worker cache hit rate, time from event to screen).
- Pipeline runtime and rows processed per night.
- Lighthouse performance and accessibility scores on mobile.
- Number of friends who used the Duel and picks made.
Resume rule: every bullet states what you built and its measured impact. Do not write a bullet until the number exists. Do not claim neural networks unless the MLP is trained and evaluated.

## Status
Last updated 2026-12-18. Full detail in STATUS.md.

- **Phase 0: done.** Scaffold, shadcn init, 8bitcn install, Playwright and Chrome DevTools MCPs, the data source check, and the Cloudflare Pages deploy (https://basketball-wizard-oracle.pages.dev, deployed by `deploy.yml` on every push to master).
- **Phase 1: done.** ESPN-only pipeline, committed cache, append-only ledger, nightly workflow (verified in Actions). The models shipped are baselines (Elo for games, season average for player lines), not trained ML. LightGBM is Phase 4.
- **Phase 1.5: done and pushed.** Ledger schema 2 (one row per model per prediction, sharded by month), display-time grading in Python and TypeScript, a statistical model and a PyTorch MLP scored against the Elo baseline in a walk-forward backtest (2026-10-20 to 2026-12-16, 396 games). Result: no model clearly beats Elo on games (Brier 0.2344 / 0.2271 / 0.2282, within noise), and the MLP does not beat the statistical model on games. The MLP leads on rebound and assist MAE. The 0.7 to 0.9 overconfidence is reduced, not fixed. Nightly CI on Python 3.12 verified in Phase 1.6.
- **Phase 1.6: done, merged and pushed.** Injury logging from ESPN (status fields only), a history backfill from the official NBA report as compiled by SportsDataverse (terms unresolved, only thin derived rows committed), lock runs every 30 minutes on game evenings that freeze predictions with the real lock time (the nightly run no longer predicts), ledger schema 3, DNP voiding with a separate count, injury features for the statistical model and the MLP. Ablation on the 396 game backtest: the features cut player MAE by about 0.3 to 1.8% (points 1.0% statistical, 1.8% MLP, each beyond 2 paired SE, though those SEs are probably too small) and did nothing for games (Brier slightly worse, within noise). Features left on. The MLP now leads on points, rebounds and assists in the backtest. Nightly CI 1 min 51 s on Python 3.12. The lock path that freezes predictions has not yet run in Actions with a due game. `README.md` and `public/data/limitations.json` written. Live record still 3 games.
- **Phase 2: done.** Model fixes first: official injury statuses collapsed onto ESPN's two-level scale (ablation unchanged in substance), a game-clustered bootstrap for the ablation intervals (all player gains still exclude 0, statistical rebounds barely), and walk-forward Platt calibration of game probabilities (the 0.7 to 0.9 overconfidence is reduced by 2 to 3 points, not fixed, and is stated in limitations). Then the UI: app shell and routes, start screen with audio (no track shipped yet), the Tonight page with timeline, game cards, player lines, headshots with fallback, lock labels, DNP badges, live versus backfilled record strip, limitations footer. Mobile Lighthouse on the start screen: performance 90 to 92, accessibility 100. 68 tests pass. Phase 3 not started.

- **Phase 3: built, partly verified, Worker not deployed.** The Worker (Durable Object gate, cache, backoff, kill switch, status and probe endpoints), the probe workflow, The Arena page (scoreboard, win probability line, combat log with pause, box score, shot chart, projections, stale banner) and the live win probability evaluation are done and tested locally against real ESPN and against a mock that forces 429, 403 and a live game. **The Worker is not deployed**: the deploy authenticates, but the Cloudflare account has no workers.dev subdomain, and choosing one is the owner's call (see STATUS.md). So there is no deployed 5 minute probe, no live-game probe and no measured play-to-screen delay yet. Live win probability scored on 77 held-out games: Brier 0.189 against 0.269 for the pre-game number alone, but 0.178 with no pre-game prior, so on that sample the prior did not help. Player projections are an unevaluated heuristic. Phase 4 not started.

- **Phase 4: done (pages), merged, pushed and audited on the deployed site.** Oracle's Record (`/record`) and Versus over time (`/versus`): per-model live and backfilled records kept apart, URL-shareable filters (record, model, stat, team, date range, result, interval or percent), rolling MAE and Brier with 95% game-clustered bootstrap bands and paired gaps to the baseline ("within noise" when the band holds 0), learning curve with standard errors, calibration per model with the 70 to 90% overconfidence, and a methods panel generated from the data files. Result on the backtest: the MLP is clear of the baseline on player MAE in most windows, nothing clearly beats Elo on game Brier, and every learning-curve gap is within noise. Live record is 3 games, so no live verdict. LightGBM models and evaluated live projections were not part of this phase and are still open. 79 Python tests pass. Phase 5 not started.
