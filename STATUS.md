# STATUS: Phases 0 and 1

Written 2026-12-17. Phase 2 has not been started.

## Summary
- Phase 1 (pipeline and ledger) is done and verified in GitHub Actions.
- Phase 0 is done **except the Cloudflare Pages deploy, which is blocked**. No live URL exists.

## What works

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

### Walk-forward backtest (backfilled, NOT the live record)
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

### Sizes
- `public/data`: 3.8 MB, of which `ledger.backfilled.json` is 3.7 MB. This is large for a page to fetch. Split or compress it before the Oracle's Record page loads it.
- `public/brand/battle-banner.png`: 2.3 MB. Optimise it in Phase 2.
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
- **No ML yet.** Elo and a season average are statistical baselines. Do not call them AI, ML, or neural anywhere on the site. LightGBM arrives in Phase 4.
- The 63.4% game record and the player win rates are backtest numbers. Label them "backtest" until the live ledger has real rows.
- The points tolerance of 20% is tight, which is why its win rate is 31.8%. Review the tolerance in `config/tolerances.json` before the Oracle's Record is public. Changing it later rewrites history, so decide before publishing.
- Python is 3.14 locally but 3.12 in CI. Tests pass in both. Pin the local venv to 3.12 if results ever differ.
- `requirements.txt` has no explicit numpy. pandas pulls it in.
- ESPN is an unofficial API and can change. Every fetch has a 20 s timeout and 2 retries, and `meta.json` records errors and last-updated time.
- Headshots depend on cdn.nba.com images, which returned 200 in the check, with a silhouette fallback planned.

## Next step
1. Unblock the Cloudflare deploy (above). SPEC.md says not to start a phase until the previous one is deployed and checked.
2. Then Phase 2: app shell, palette tokens in `tokens.css`, start screen with audio, Tonight page reading `public/data/*.json`.
3. Check the shadcn MCP in `/mcp`.
