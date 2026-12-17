# Data sources

Everything here is free. Nothing is paid, nothing needs a key. Every source is unofficial or third party in some way, so each fetch has a timeout and the site shows a "last updated" state.

## Games, box scores, rosters, live scores

**ESPN site API** (`site.api.espn.com`, unofficial, undocumented). Schedules, final box scores, game summaries, live scoreboard. No stated terms for the API. It can change or disappear without notice. Cached in `pipeline/cache/*.csv.gz`.

## Injury status, live logging

**ESPN site API, `/injuries` endpoint.** Fetched nightly and at each lock run. Only ids and the status word are kept (`player_id`, `team_id`, `status`, `fetched_at`). The `longComment`, `shortComment` and `details` text fields are dropped in `normalize()` and are never written to disk or published. ESPN publishes only "Out" and "Day-To-Day", a coarser scale than the NBA report. Day-To-Day is mapped to "questionable".

Stored as a delta log (`pipeline/cache/injury_log.csv.gz`, a row only when a status changes) plus a snapshot list (`injury_snapshots.csv`, one line per fetch). About 800 bytes gzipped for a full 114 player report.

## Injury status, historical backfill (2025-26 and 2026-27 to date)

**Official NBA injury report, as compiled by SportsDataverse.**
- Release: https://github.com/sportsdataverse/sportsdataverse-data/releases/tag/nba_stats_injury_report
- Files used: `injury_report_2026.csv` (2025-26) and `injury_report_2027.csv` (2026-27). Every 15 minute version of every report, parsed from the NBA's published PDFs.
- Licence: the compilation is CC BY 4.0. Attribution: "Data: SportsDataverse (sportsdataverse.org), CC BY 4.0". Their DATA-USE.md states they cannot grant rights the original providers hold, so the NBA's terms still apply to the underlying reports.
- Not mirrored. The raw release (about 86 MB of CSV, with free text reasons) is downloaded locally, reduced by `python -m pipeline.injury_hist --build`, and only the reduced tables are committed: the last report version published at or before the nominal lock (tipoff minus 90 minutes), per game and team. Columns: game id, player id, team id, status, report time. No reason text, no version history. About 75 KB plus a 20 KB coverage table.
- Name to player id matching: the release's own `person_id` is an NBA id. The cache uses ESPN ids, so players are matched by normalised name within the team (accents, punctuation and Jr/Sr/II/III removed), falling back to a name that is unique league wide. Measured: 96.6% of listed player rows match (15,577 of 16,119). The rest are mostly players who never appear in an ESPN box score, so they could not be a model input anyway.
- Report times in the release are US Eastern, naive. They are converted to UTC. Reports stamped before 08:00 Eastern are dropped (placeholder midnight rows). "NOT YET SUBMITTED" shell rows are not counted as a report.

**Terms status: unresolved, low risk, stated plainly.** nba.com returned 403 to automated fetches of its Terms of Use, so the current text was not read directly. The secondary reading is that NBA statistics may be used with attribution for non-commercial purposes, and that bulk "databases of comprehensive, regularly updated statistics" need consent. This project publishes no raw reports, only model predictions, and a thin derived file of status rows for games it predicted. It is free, non-commercial, and not affiliated with the NBA or ESPN. Read https://www.nba.com/termsofuse in a browser before widening what is published.

### Sources checked and not used
| Source | Why not |
|---|---|
| `nbainjuries` (PyPI, MIT code) | Works, but needs Java and tabula-py, and re-parsing every PDF is slow. The SportsDataverse release is the same upstream data already parsed. The code is MIT, the data is the NBA's. |
| Statsurge injury CSVs | Ends June 2024, discontinued in 2025-26, no licence stated. Does not cover either season. |
| Kaggle "2016-2025 NBA Injury Data" and similar | Pro Sports Transactions injured list moves, not report statuses. Ends January 2025. Licence unknown. |
| `llimllib/nba_data` injury_report | Documented in an issue only, no visible licence, README disagrees. Not needed. |

## Mixing sources

The two injury sources are never mixed inside one lookup. The backtest and backfilled ledger use the NBA report (five statuses). Live rows use the ESPN log (two statuses). The model sees the same feature definitions in both, but the inputs come from different scales. This is a real difference and is listed under Known limitations.
