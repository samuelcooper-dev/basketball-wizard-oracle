# Basketball Wizard: The Oracle

A free, shareable, dark fantasy NBA web app. It predicts games and player stat lines, publishes a public record of when it was right and wrong, shows live games with live predictions, and lets friends duel the model. Purely predictions and analytics. No film study, no manual stat logging.

Read SPEC.md for the full plan. This file holds the rules that apply to every task.

## Hard rules
- **Free only.** No paid APIs, no paid hosting tiers, no runtime LLM calls. Models run in CI and ship as JSON.
- **Honest claims.** Never call anything AI, ML, or neural unless a trained model produces it. Every accuracy number shown on the site must come from the ledger, never hand typed.
- **Unofficial data sources can break.** Every fetch has a timeout, a fallback source, and a visible "last updated" state. Never let the UI crash on a missing field.
- **No copyrighted game or music assets.** Music must be royalty free, with the license recorded in `public/audio/LICENSES.md`.
- **No secrets in the repo.** Supabase anon key only in client code. Anything else goes in GitHub or Cloudflare secrets.
- **Stay inside this repo folder.** Do not read, edit, or delete anything outside it.
- **Model labels are earned.** Call something a neural network only after the MLP is trained, backtested, and scored. The site always shows the statistical model and the MLP side by side.
- **The ledger stores raw predictions, intervals, and actuals.** Win or loss is computed at display time from `config/tolerances.json`. Never bake a tolerance into stored history.
- **Never read or use credential files outside this repo** (wrangler config, gh tokens, SSH keys, browser profiles). Deploys use the GitHub Actions secrets only.
- **State limitations.** Any new accuracy claim must be accompanied by the relevant limitation. Keep the Known limitations section of `README.md` and `public/data/limitations.json` current.
- **No third-party commentary.** Do not store or republish third-party commentary text (for example ESPN injury comments). Store only status fields.
- **README at the end of each phase.** Update `README.md` in the same format as the author's other projects: Problem, Tech Stack, How It Works, Key Technical Decisions, Results (real numbers only), Known Limitations, Screenshots (captured with Playwright into `docs/screenshots/`), and the live link.
- **Local Python:** if 3.14 breaks LightGBM or PyTorch, pin 3.12 with uv. CI stays on 3.12.

## Stack
- Frontend: Vite, React, TypeScript (strict), Tailwind, shadcn/ui with the 8bitcn registry, Motion for animation.
- Pipeline: Python 3.12, pandas, LightGBM, PyTorch (CPU), run by GitHub Actions nightly. Writes JSON to `public/data/`.
- Live proxy: Cloudflare Worker, 10 second edge cache, CORS enabled.
- Duel and reactions: Supabase free tier, row level security on.
- Hosting: Cloudflare Pages.

## UI rules (this is how we avoid CSS trouble)
- **Components come from the shadcn MCP.** Install with `pnpm dlx shadcn@latest add @8bitcn/<component>` or the standard shadcn registry. Do not hand build buttons, cards, dialogs, tabs, tables, or inputs.
- **No hand written global CSS** beyond one file, `src/styles/tokens.css`, that defines the theme as CSS variables mapped to shadcn's variable names. Change the look by changing tokens, not by overriding components.
- Layout with Tailwind utilities only. No inline style blocks except for dynamic values like chart colors.
- Brand assets: only `public/brand/wizard.png` (wizard dunk logo) and `public/brand/battle-banner.webp` (start screen background; the original PNG lives in `assets-src/`, which is not served). Nothing else comes from the old project.
- Palette tokens: bg `#0a0a0f`, panel `#12101c`, purple `#6B3FE0`, purple dark `#3E1F8C`, purple light `#9878F8`, gold `#F5B82E`, cyan `#3CE6FC`, success `#4CDB6E`, danger `#FF3B5C`, text `#EDEBFF`, dim text `#8C86B8`.
- Fonts: the pixel font shipped by 8bitcn for headings and big numbers only. Dense tables and long text use a readable font (Inter or JetBrains Mono). Pixel fonts are unreadable in tables.
- Naming map, use everywhere: Predictions = Prophecies. Accuracy ledger = Oracle's Record. Live games = The Arena. Players = Heroes. Awards = Trials. MVP = The Crown. Friends vs model = The Duel. Leaderboard = The Guild.
- CRT scanline overlay is optional and off by default on mobile.

## MCP tools available
- **Playwright MCP:** drive and screenshot the running app, check console errors, test flows.
- **shadcn MCP:** search and install components from registries. Always check the registry before writing a component.
- **Chrome DevTools MCP:** inspect computed styles and layout, read the console and network, run performance traces. Use it when something looks wrong and Playwright screenshots do not explain why.
- **Context7 (if installed):** current docs for React, Tailwind, Motion, Cloudflare Workers, Supabase.

## Quality bar (run before calling anything done)
- Zero console errors on every page.
- Screenshot every page at 390px and 1440px and review them.
- Start screen works with and without audio, and with reduced motion.
- Live page shows a stale banner when the feed is blocked.
- Keyboard reachable, visible focus, text contrast at least 4.5:1.
- Mobile Lighthouse performance and accessibility scores recorded in STATUS.md.

## Unattended runs
- Work one phase at a time as listed in SPEC.md. Stop at the end of the phase you were assigned.
- Commit small and often on a branch per phase.
- If a data source is blocked or a step fails twice, write it to STATUS.md and move to the next independent task. Do not invent data and do not loop.
- When you stop, write STATUS.md: what works, what is blocked, what you measured, and the next step.
- Update the Status section of SPEC.md after each phase.
- Log metrics as you go (see "Metrics to capture" in SPEC.md). They become resume bullets.
