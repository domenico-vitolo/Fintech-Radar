# Fintech Radar: Progress Log

Updated at the end of every milestone (see [IMPLEMENTATION-PLAN.md](IMPLEMENTATION-PLAN.md)). Newest entry on top. Each entry: what was built, deviations from the docs, gotchas, owner decisions.

---

## Overview redesign (15 Dec 2026): built, awaiting owner check
- **Why:** design review at 375 / 1024 / 1440 px (UI-UX §14): muted text on grey tiles failed AA (4.40:1), hidden H1 and skipped heading levels, 21–36 px tap targets, AI violet too close to launch blue, the feed 2.5 screens down on phones, a one-bar AI chart, the 🇦🇹 emoji shown as "AT" on Windows. Mockup: `mockup/overview-v2.html`.
- **Built:**
  - `templates/index.html.j2`: lead with a visible H1 ("4 customer-facing changes this week, from 3 of the 16 fintechs we watch"), Report + PDF buttons, stat row, and the "What the agent read this week" panel (checked → dropped by reason → kept, run status). Data from `site.lead_numbers()` (same definitions as `metrics.py`); `meta.json` gains `reports` (week → number) for the feed's week links.
  - `web/app.js` rewritten: sticky filter bar (Filters (n), period, type toggles, Austria), filter sheet as a native `<dialog>` (centred window on desktop (was a right-side drawer until 15 Dec), bottom sheet on phone; every group incl. company search; Clear all / Show N updates), removable active-filter chips, feed grouped by week with report links, full summaries, HTML/CSS stacked weekly chart with table toggle, "Activity by company" grid (company names filter the page). No inline styles (CSP): bar heights set through the CSSOM.
  - `web/styles.css`: new tokens (`--text-muted #5F6672`, AI `#BE185D`), 6/4 px radius, Overview layout, 44 px targets; report tiles white with a hairline. About moved into the tabs; "Source code ↗" in the top bar and phone menu.
  - Chart.js removed (`web/vendor/chart.umd.min.js`), UI-UX §3.1, §4, §5.3–5.6, §6, §7, §12 and TDD updated.
  - `prompts/extract.md`: titles in sentence case (stored titles keep their old case until re-extracted).
- **Checked** in the browser at 375 and 1440 px: Filters opens the sheet, checkbox changes apply and update the URL (`?market=AT` → 14 updates), company search, Show N updates closes, chip ✕ removes a filter, period + type toggles, empty state + Clear filters, View as table, company links in the grid, phone menu; no horizontal scroll.
- **Tests:** 212 passing, `ruff check radar tests` clean.
- **Owner to do:** look at the Overview on phone and laptop; README screenshots in `docs/screenshots/` still show the old design.

## Milestone 8: README and launch (15 Dec 2026): built, awaiting owner check and the first Monday run
- **Built:**
  - `README.md`: problem and hypothesis, how it works (pipeline diagram + 5 steps), the 16 companies, sources, cost (€0), quality control (owner review checklist from M7, validator, tests), limitations (weekly only, no help centers, no Google Play, only what companies publish, AI can be wrong, no App Store backfill), run-it-yourself commands, disclaimer verbatim (UI-UX §11). Screenshots in `docs/screenshots/` (overview 1440 px, Report #1 1440 px, overview phone 390 px), taken with Playwright from the locally built site.
  - **Monday schedule on** in `weekly.yml`: `0 5 * * 1` (main, 06:00 Vienna in winter) and `0 11 * * 1` (catch-up, `--if-incomplete`). New test `test_weekly_workflow_monday_schedule` also checks that the MODE expression matches the catch-up cron string exactly.
- **UI-UX §13 final checks** (scripted with Playwright on the local site, all 6 page types × 375 / 768 / 1024 / 1440 px): no horizontal scroll, disclaimer on every page, no images besides the favicon, no console errors; `?market=AT` filters the feed (15 → 14 updates), `?type=ai_feature` → 2, filters survive reload; `prefers-reduced-motion` → no transitions. Keyboard, contrast, charts' table view, states and PDFs were checked in M5–M7 and nothing they depend on changed.
- **Fix found by the checks:** the feed's "More" button (clamped summaries) was 24 px tall on phones, below the 44 px touch target. Now `min-height: 44px` with margins changed so it sits in the same visual spot.
- **Tests:** 212 passing, `ruff check .` clean.
- **Deviations:** none.
- **Gotchas:** GitHub can start scheduled runs several minutes late, and disables schedules in repos with no activity for 60 days (the weekly data commits count as activity).
- **Owner to do:** read the README on GitHub and the site on phone and laptop; after the first automatic run (Mon 21 Dec 2026) check it's green and Weekly Report #5 is on the site → PRD Definition of Done #3 met, scope frozen.

## Milestone 7: 4-week backfill (14–15 Dec 2026): done, owner approved
- **Built:**
  - `python -m radar backfill [--weeks N] [--company id] [--data-dir] [--fixtures] [-q]` (`pipeline.run_backfill`): the last N complete weeks (default `run.backfill_weeks` = 4) run **oldest first, one week window each**, so each week gets its own run log (`mode: backfill`), dropped list and report (#1 = oldest). One Gemini client for all weeks, so the call caps count across the whole backfill. Weeks already complete are skipped (W50 from M6). If a week stays incomplete (daily limit, cap, overload), the backfill **stops at that week** and the next run resumes it. At the end every stored report is renumbered and its metrics recomputed (`report.refresh_report`: prose kept, no call). Prints a week table and the Gemini calls.
  - `run_week`: run logs hold **that week's** Gemini usage (a client can serve several weeks). After writing a week's report, **later reports are refreshed** (number, "Δ vs last week", "AI features tracked"), so re-running an older week keeps them right.
  - `summary --weeks N`; the workflow's `backfill` mode writes all 4 weeks to the job page.
  - `tests/conftest.py`: every test runs with blank `GEMINI_API_KEY` / `FIRECRAWL_API_KEY` and live collection raises (see gotchas).
- **Fixes found by the run:**
  - `out_of_window` drops are **no longer marked seen**: an item outside the week being run belongs to another week and must be processed when that week runs (otherwise the backfill's older weeks would hide the newer weeks' items).
  - An App Store version released **after** the window isn't saved as the snapshot, or the later week's run would never see it. This also fixes a weekly-mode gap: a version released on a Monday before the 06:00 run was saved and then skipped the next week.
  - **Translation twins after extraction:** same company + same date + title score ≥ 75 now merges too (`SAME_DAY_TITLE_MATCH`). In W47, bunq's German and English Wero releases were kept as 2 updates ("launches" / "adds", score 82). The closest distinct same-day pair (Klarna) scores 61. W47 re-run via the workflow (`rerun`, run 49417357446): merged, 6 other-language URLs in "also seen in".
- **Tests:** 211 passing (new `tests/test_backfill.py`: oldest-first weeks with their own logs/reports, out-of-window not seen, stop on daily limit + resume, renumbering an existing report without calls, App Store snapshot after the window, CLI `--fixtures`, re-run refreshes later reports, tests can't reach Gemini; same-day twin merge in `test_dedupe_store_pipeline.py`). `ruff check .` clean.
- **Live backfill** (workflow `backfill`, run 49414133030, 16 min, green, deployed): W47 6 kept / 9 dropped, W48 4 / 4, W49 2 / 10, W50 skipped (complete). All 16 companies `ok` every week, 0 queued, validator found nothing to fix (no report warnings). Gemini **48 Flash-Lite + 3 Flash** (one report call per week), €0. Firecrawl ~85 credits (32 + 27 + 26). W47 re-run: 10 Flash-Lite + 1 Flash, 0 Firecrawl.
- **Result:** Weekly Reports **#1 (W47, 5 updates), #2 (W48, 4), #3 (W49, 2), #4 (W50, 4)**, web + PDF, live on https://domenico-vitolo.github.io/fintech-radar/reports/ (all pages and PDFs 200). Trends: 2 in #1 (2 companies each), none in #2–#4 ("no theme at two or more companies").
- **Deviations from the docs:**
  - Weeks run one by one (TDD §7.2 says "a 4-week window"): own run log and dropped list per week, simple resume. Listings are read once per week (4×); Firecrawl cost is still well inside the free plan.
  - Volume far below the TDD's ≈ 400 Flash-Lite calls: the sources publish ~10–20 items a week, and App Store history can't be backfilled (TDD §7.3).
  - No listing pagination was added: every listing reached back to W47 (N26 showed its 3 newest releases, enough for these weeks).
- **Gotchas:**
  - ⚠️ **Accident during the build:** the M1 placeholder test `main(["backfill"]) == 2` ran the real backfill once the command existed. With the key in the local `.env` it ran twice (one run with half-finished code) and wrote W47–W49 into the local `data/` (≈ 64 Gemini calls, a few Firecrawl credits, nothing pushed). `data/` was restored to the committed state (a copy is in the session scratchpad); the test was replaced, and `tests/conftest.py` now blanks the keys and blocks live collection for every test.
  - Pages often change a little between reads (dynamic content, Jina vs Firecrawl), so their content hash changes and a re-run sends them to Gemini again (W47 re-run: 9 of 22 re-checked). The model's verdicts can differ between runs: the Klarna × Adyen item was `product_launch`, after the re-run `ai_feature`; titles were reworded. Stored update IDs come from the URL, so nothing is duplicated.
  - bunq's merged Wero update links to the German release (both twins had the same rank and date); the English one is under "also seen in".
  - W48 is Klarna-only (1 of 16 companies active) and W49 has 2 updates: real quiet weeks, the newsrooms were read.
- **Owner review (15 Dec 2026):** Reports #1–#4 approved with the M7 checklist (claims vs sources, trends ≥ 2 companies, nothing invented, PDFs).
- **Next:** Milestone 8 (README, Monday schedule on, launch).

## Milestone 6: Automation and going online (14 Dec 2026): done, owner approved
- **Built:**
  - **Firecrawl client** (`radar/collect/base.py`): `/v2/scrape` (markdown, `onlyMainContent`, 60 s timeout, default PDF parser = text then OCR), paced 1 per 6.5 s (free plan: 10 scrapes/min), retries on 429/5xx, page cap per run (`max_firecrawl_pages_per_run`), credits counted (1 + parsed PDF pages) into `RunLog.firecrawl_credits`. HTTP 401/402 (bad key / credits used up) turns Firecrawl off for the rest of the run; the run carries on with the free readers. Key from `FIRECRAWL_API_KEY` (env or local `.env`), never logged.
  - `read_page`: Jina first, Firecrawl when Jina fails, returns a bot-check page or no readable text (image-only PDFs). Used for articles and RSS teasers. Listings try readers in order: `firecrawl` → jina → http; `jina` → firecrawl → http; `http` → jina → firecrawl.
  - `python -m radar summary --week W [--append FILE]` (`radar/summary.py`): status, report, per-company table, drops by reason, Gemini usage per model, Firecrawl credits, warnings. The workflow appends it to the job page.
  - `.github/workflows/weekly.yml`: `workflow_dispatch` with mode `weekly` / `catchup` (`--if-incomplete`) / `rerun` (week input, validated by `Week.parse`, passed via env) / `backfill` (M7). Steps: Python 3.12 + pip cache, Playwright Chromium (cached), pipeline (secrets only in this step; `continue-on-error`), commit `data/` as github-actions[bot] (pull --rebase, push), run summary, build-site, upload Pages artifact; separate `deploy` job (`deploy-pages`, environment `github-pages`). Pipeline failure → no deploy (previous site stays live), job red at the end. The two Monday crons are written but commented out (switched on in M8). Timeout 45 min (330 for backfill).
  - Real repo URL in the User-Agent and footer (`REPO_URL` in base.py = `site.repo_url`, a test keeps them equal); `site.base_url` = Pages URL (Open Graph). CI actions bumped to checkout@v7 / setup-python@v7.
- **Tests:** 202 passing (new: Firecrawl parse/credits, bot-check and image-PDF fallback, no key = no calls, firecrawl-first listing, 402 off-for-run, page cap, User-Agent = settings; `tests/test_automation.py`: summary, summary CLI, workflow shape incl. secrets only in the pipeline step). `ruff check .` clean.
- **GitHub (14 Dec 2026):** repo `domenico-vitolo/fintech-radar` created public by Claude via `gh` (owner asked), all history and tags pushed, Pages enabled with source "GitHub Actions" (`gh api …/pages build_type=workflow`). Secrets `GEMINI_API_KEY`, `FIRECRAWL_API_KEY` added by the owner (`gh secret set -f .env`).
- **First online run** (manual `weekly`, run 49407189272, 6 min + 16 s deploy, green): 2026-W50, 18 found → **4 kept**, 13 dropped, 0 queued, all 16 companies `ok`. Gemini 20 Flash-Lite + 3 Flash calls (3 overload waits, no fallback), €0. Firecrawl ~7 credits (Trade Republic listing + PDFs). Data committed by the bot (`data: 2026-W50 (weekly run)`). Site live at https://domenico-vitolo.github.io/fintech-radar/ (index, report, 203 KB PDF all 200; no console errors).
- **Deviations from the docs:**
  - **Jina stays the first reader; Firecrawl is the fallback** (TDD §7.3 has Firecrawl first). Jina is free and keyless and worked for most sources in M2–M5; Firecrawl's 1,000 credits/month are kept for the pages Jina can't read. A weekly run costs ~5–10 credits.
  - Extra workflow mode `catchup` (same as the 11:00 cron) so it can be started by hand.
  - Firecrawl's response has no publication-date field; dates come from the listing, Jina's header or the page metadata as before (Firecrawl metadata meta tags are tried if present).
- **Source changes:**
  - **Trade Republic:** its press list no longer comes through Jina or plain HTTP (also with the M5 code, 14 Dec); Firecrawl reads it and the PDFs (OCR), so full press-release text instead of headline-only.
  - **Scalable Capital → App Store only** (`fetch: none`): Firecrawl reads the newsroom, but it only lists press coverage by other outlets (faz.net etc., newest 15 Mar 2026), no own announcements.
- **Repo cleanup before going public:** all 16 local commits rewritten to the owner's GitHub noreply author email (`364488926+domenico-vitolo@…`, name kept "Fintech Radar"), repo-local `user.email` set to it. `bp.html` / `tr.html` (saved copies of Bitpanda / Trade Republic web pages from research, committed in M1) removed from history and git-ignored; the files stay on disk.
- **Gotchas:**
  - The site says "next run Mon 21 Dec" although the schedule is off until M8; it will be true once the crons are switched on.
  - `gh` is logged in on this PC as `domenico-vitolo` (repo scope); used for repo creation, Pages and starting runs (`gh workflow run weekly.yml -f mode=weekly`).
  - W50 now keeps 4 updates (M4's scratch run kept 5): same sources, model judgement varies a little between runs.
- **Owner check (14 Dec 2026):** approved (public site on laptop and phone).
- **Next:** Milestone 7 (4-week backfill: implement `python -m radar backfill`, run it via the workflow's `backfill` mode).

## Milestone 5: Report web page, PDF and website (14 Dec 2026): done, owner approved
- **Built:**
  - `web/`: production front end from the approved mockup. `styles.css` (mockup CSS + print/PDF rules, skeletons, notices), `app.js` (Overview: tiles, filter chips / phone bottom sheet, Chart.js charts with "View as table", feed with "Show more" and "More" on clamped summaries), `site.js` (icons, phone menu, run-status details, report contents highlight), `favicon.svg`, `vendor/` (Chart.js, Lucide, copied from the mockup).
  - `templates/`: `base.html.j2` (top bar, footer with disclaimer and repo link, CSP `default-src 'self'`, Open Graph), `index`, `reports` (archive), `report` (7 sections, "↗" link after every claim, tables from data, print-only cover), `companies`, `about`, `macros`.
  - `radar/render.py`: Jinja environment and report context; `render_pdfs` prints each report page with Playwright Chromium (A4, print CSS, header = report title + period, footer = disclaimer + "page / total") from a throw-away local HTTP server, so the page's CSP works as on the real site. A failed PDF never stops the build: its download links are hidden (TDD §12).
  - `radar/site.py`: `build_site` → `site/` as in TDD §10.3 (`index.html`, `companies.html`, `about.html`, `reports/index.html`, `reports/<week>.html` + `.pdf`, `data/updates.json`, `data/meta.json`, `assets/`, `.nojekyll`). All links are relative, so the site works under GitHub Pages' `/<repo>/` prefix.
  - CLI: `python -m radar build-site [--data-dir] [--out] [--no-pdf]`; `run --fixtures --data-dir X` now writes the offline run into X. CI builds the site on fixture data (`--no-pdf`).
  - Settings: new optional `site:` block (`repo_url` placeholder, `base_url: null`); both set in M6.
  - `.claude/launch.json`: new `site` preview (port 8766, serves `site/`).
- **Tests:** 190 passing (new `tests/test_site.py`: files and data, every page has the disclaimer, one H1, no inline scripts/styles/handlers (CSP), every internal link resolves, external links open in a new tab with `noopener`, every executive-summary/trend claim links to its sources, quiet week, failed company, run status / next run, empty data, real PDF render (< 2 MB, clickable links; skipped if Chromium is missing), PDF failure hides the link). `ruff check .` clean.
- **Check data:** the real W50 data from the M4 live run (copied to the session scratchpad; `data/` still empty, as agreed). Report #1 PDF: 4 pages (cover + 3), 121 KB, 21 clickable links. No browser console errors on any page; no horizontal scroll at 375 px. (PDF size before the fonts; 311 KB with them.)
- **Deviations from the docs:**
  - Fonts: vendored as planned (owner OK, 14 Dec 2026), see below. `web/fonts.css` is a fixed file (latin + latin-ext subsets with `unicode-range`), not generated.
  - Overview: "this week" = the newest week that was run or reported (not the calendar week). Charts show only tracked weeks (max 8), not 4 empty ones; with one week of data there is one bar. "Items checked" follows the company filters (category, market, company) but not type/topic (dropped items have no type).
  - "Market" filter = company availability (AT / EU / UK), as in the mockup. The PRD's "home country" filter is not offered (UI-UX §3.1 and the approved mockup don't have it).
  - Filters use `history.pushState` (UI-UX: back/forward restores filters) instead of `replaceState` (TDD §10.3). Period filter gained "All".
  - About → "Cost and tech" says €0 (free plan, owner decision 14 Dec) instead of the mockup's €3–6.
  - About added to the phone menu (the mockup hid it on phones). Report pages have no charts (as in the mockup), so the PDF has none.
  - Tracked weeks start at the first run/report week: an out-of-window item stored under an earlier week doesn't make that week "tracked".
- **Gotchas:**
  - Playwright 1.66 needs its own Chromium build: ran `python -m playwright install chromium` locally (the M6 workflow must do `playwright install --with-deps chromium`).
  - CSP `default-src 'self'` blocks inline `<script>`, `style="…"` attributes and `onclick` in markup; the templates and `app.js` avoid all three (a test enforces it).
  - The 🇦🇹 flag in the market badge shows as "AT" on Windows (no flag emoji there); always paired with "Austria".
- **Fonts (owner OK, 14 Dec 2026):** Inter (400–600) and Source Serif 4 (400–600 + italic) downloaded from Google Fonts as variable woff2, `latin` and `latin-ext` subsets (6 files, 265 KB), into `web/fonts/` with their SIL OFL 1.1 licences (`OFL-Inter.txt`, `OFL-SourceSerif4.txt`). Served from the same origin (CSP `'self'`), Inter preloaded on every page and Source Serif 4 on report pages. The PDF embeds them (Chromium writes variable fonts as Type 3 glyphs with text mapping, so text stays selectable); Report #1 PDF is now 311 KB.
- **Phone check:** `site-lan` preview (port 8767, bound to 0.0.0.0) so the owner could open the site from a phone on the home Wi-Fi (`http://<PC Wi-Fi IP>:8767`). Needed the owner to set the home Wi-Fi to the Private profile and allow Python in Windows Firewall (Windows blocks incoming connections on Public networks).
- **Owner check (14 Dec 2026):** approved on laptop (browser pane) and phone: Overview, filters and `?market=AT`, Reports, Report #1 and its PDF, Companies, About.
- **Next:** Milestone 6 (automation and going online).

## Milestone 4: Weekly report (14 Dec 2026): done, owner approved
- **Built:**
  - `radar/metrics.py`: all TDD §9 numbers in code (updates this week, Δ vs last week, AI features tracked since the first report + running tally per company, pricing changes, items checked / filtered out by reason, by company / type / topic, top 5 most active, companies active, AI role split, companies not checked / partial, queued, deep-dive and quiet topics, a digest of the week's update set). `per_week_by_type` for the M5 charts.
  - `prompts/report.md` + `radar/report.py`: one Flash call (JSON schema) with the week's update records (ids, no URLs). **Validator:** unknown ids removed (block left with none dropped); AI-tracker blocks may only cite `ai_feature` records, deep-dive paragraphs only records of that topic; trends need ids from ≥ 2 companies (`company_count` computed in code); deep dives only for topics with ≥ 2 updates; quiet topics recomputed in code; URLs stripped; executive summary max 5; numbers in prose not found in the metrics or the cited records → warning; hype words → warning. Any problem → one retry with the problems fed back, the better answer kept.
  - **Fallbacks:** 0 updates → no call, quiet-week report; answer unusable twice / invalid JSON twice → code-only report "Analysis unavailable this week" (final); Gemini daily limit / overload / cap → code-only report with `analysis=pending`, run stays incomplete so the `--if-incomplete` catch-up writes the prose. Re-running a week with an unchanged update set reuses the stored prose (no call).
  - `report_markdown`: the full report (PRD §8, now 7 sections) with "↗" source links after every claim, metrics tables, AI tracker table, pricing table, quiet topics line, appendix, disclaimer. The HTML/PDF (M5) renders the same `ReportDoc`.
  - Pipeline: steps 6–7 run at the end of `run_week`; `RunLog.report_generated` set; `complete` = nothing queued **and** report final. Report number = position of the week among stored reports.
  - CLI: `run` gains `--report-md FILE` and `--force-report`; new `python -m radar report --week W [--data-dir] [--force] [--md FILE]` (rewrites one week's report from stored data, no collection).
  - Offline fixtures: `tests/fixtures/pipeline/report_responses.json` (first answer has an invented id, a one-company trend, a deep dive for a quiet topic and a URL; the second is clean), so CI's `run --fixtures` exercises the retry.
- **Tests:** all passing (new `tests/test_report.py`: metrics, every validator rule, quiet week, retry, code-only fallback, pending + catch-up, reuse/force, numbering, markdown links; pipeline tests extended). `ruff check .` clean.
- **Live run** (all 16 companies, 2026-W50, scratch data folder, `data/` untouched): 19 candidates → 18 checked → **5 kept**, 13 dropped (8 bug-fix-only App Store notes, 2 marketing, 2 partnership without customer impact, 1 not customer-facing). Gemini: 19 Flash-Lite + **1 Flash** call (validator found nothing to fix), €0. Report #1 written: Trade Republic (Croatia/Bulgaria launch, joint account), Klarna (BESTSECRET checkout, 16 markets), eToro (app redesign), Starling (payee pictures/nicknames); 4 deep dives, 1 trend.
- **Deviations from the docs:**
  - The model gets only the update records and the list of deep-dive topics, **not the metrics or previous-week counts** (TDD §8.2 input): it is told not to state counts at all, so it has no numbers to get wrong; all numbers are rendered from `metrics`.
  - `quiet_topics` and trend `company_count` are not asked from the model; code fills them in.
  - New `ReportDoc.analysis` field (`ok` / `quiet_week` / `unavailable` / `pending`) so the renderer and the catch-up run know why prose is missing.
  - "Items checked" = the week's kept + dropped files (not the run log, which only counts that run). "Δ vs last week" is shown only if last week was actually run (run log or updates), otherwise "first week tracked".
  - Pricing direction in tables is labelled "cost to customer" (a higher Saveback/interest is `down`, shown "↓ Decrease"), to avoid misreading.
  - Advisor step: this session already ran on Opus, so plan and review were done in-session (no separate Opus subagent).
- **Gotchas:**
  - Revolut's listing gave no article links in this run (Jina bot-check, intermittent as noted in M3); Revolut's App Store check still ran. Scalable Capital `failed` as expected (JS newsroom). Both to re-test with Firecrawl in M6.
  - Trade Republic's two press releases were again headline-only (image PDFs); their summaries come from the long listing headlines.
- **Owner decision (14 Dec 2026):** section "What this means for incumbent banks" removed from the report (prompt, schema, validator, renderer, PRD §8, TDD §6.3, UI-UX §3.3, mockup). The report now has **7 sections**; the appendix is section 7.
- **Owner check (14 Dec 2026):** report passed (links checked against claims, numbers against the appendix).
- **Next:** Milestone 5 (report web page, PDF and website).

## Milestone 3: AI extraction on 3 companies (14 Dec 2026): done, owner approved (go)
- **Built:**
  - `radar/llm.py`: Gemini client (`google-genai`, temperature 0, JSON schema output, `thinking_level: minimal` for extraction). Overload (503/5xx/timeouts) → waits 10 s, 30 s → same request on the fallback model; per-minute 429 → waits the delay Google asks for; daily-limit 429 → `QuotaExhausted` (run stops extracting, rest queued); call cap per run; invalid JSON / schema → one retry with the error fed back; usage (calls, tokens, fallback uses, overload waits) per model. Key only from `GEMINI_API_KEY` (env or local `.env`, read by a tiny built-in loader). `FakeBackend` for tests.
  - `prompts/extract.md` + `radar/extract.py`: extraction prompt (keep/drop rules from PRD §7.2, topic definitions from PRD §7.4, English output, quote copied verbatim); hard rules before any call (outside window, App Store "bug fixes and improvements" only in EN/DE, no text); small output repairs before validation (trim title/summary, dedupe topics, clear pricing/AI fields that don't apply); quote check (normalized match, `...` allowed): first miss → one retry → kept with `confidence=low`, second miss → `unverifiable`.
  - `radar/dedupe.py`: skip URLs already in `seen.json` with the same hash; merge same-company candidates (same URL, similar title, or same release in another language on the same day: bunq); after extraction merge again on the English titles.
  - `radar/store.py`: typed load/save for updates, dropped, seen, snapshots, run logs; week files merged by key so re-runs and resumed runs never lose data.
  - `radar/pipeline.py`: `run_week` = collect → dedupe → extract/filter → store → RunLog; queued items (daily limit, cap, overload) are not marked seen and their App Store snapshot is not saved, so **re-running the week resumes**. `review_markdown` prints the check list (kept with summary/type/topics/link, dropped with reason, Gemini calls).
  - CLI: `python -m radar run [--week] [--company id] [--data-dir] [--dry-run] [--fixtures] [--if-incomplete] [--review file] [-q]`. `--fixtures` = offline run on `tests/fixtures/pipeline/` (recorded candidates for Revolut, Wise, Trade Republic + fake LLM answers); added to CI.
- **Tests:** 157 passing (`test_llm.py`, `test_extract.py`, `test_dedupe_store_pipeline.py`, new collector cases), all with a fake Gemini. `ruff check .` clean. Offline pipeline run passes.
- **Live model list (14 Dec 2026):** `gemini-3.5-flash-lite` and `gemini-3.1-flash-lite` present ✅. Flash models listed: 3.5, 3.6, 3.7 (`3.7-flash-08-2026`) and 3.8 (version field just "3.0"). **Report model set to `gemini-3.7-flash`** (newest with a dated stable version); 3.7 Flash and 3.8 Flash both answered a test call on the free plan. Re-check 3.8 in M4 if wanted.
- **Free-plan limits:** Google's rate-limit docs page no longer lists free-tier numbers; it says they "can be viewed in Google AI Studio" (aistudio.google.com/rate-limit, needs the owner's sign-in). Working assumption unchanged from Mimmo (Flash-Lite ~500/day, Flash ~20/day). Seen today: 503 "high demand" a few times, all absorbed by the waits (no fallback needed).
- **Live test** (Revolut, Wise, Trade Republic; separate scratch data folder, `data/` untouched; ≈ 24 Gemini calls in total incl. model checks and re-runs after fixes, €0):
  - 2026-W50: kept 2 (Trade Republic: free joint account with 2.5 % interest; launch in Croatia and Bulgaria), dropped 2 (Revolut 10.160 and Trade Republic App Store notes: "improvements/fixes" → `bugfix`, decided by the model). Wise and Revolut's newsroom: no posts that week (real quiet week).
  - 2026-W49 (extra, because W50 was thin): kept 1 (Revolut: first UK ATMs, 30 Nov).
- **Deviations from the docs:**
  - Title matching uses `rapidfuzz.token_sort_ratio ≥ 85`, not `token_set_ratio`: the latter scores ~90–100 when one title's words are mostly inside the other's, merging different news.
  - **Headline-only fallback:** when an article can't be read (Trade Republic's press releases are image-only PDFs with no text layer; bot-check pages), the listing headline becomes the text, marked `[Headline only…]`; the prompt summarises only the headline and confidence is capped at `medium`. Firecrawl (M6, OCR on PDFs) may read the full PDFs.
  - Bot-check / error pages ("Just a moment…", "Verify you are human") are detected and never sent to the model. Revolut serves one to Jina intermittently.
  - `markets` holds only what the text states (never guessed from URL or company); can be empty.
  - New setting `limits.min_seconds_between_calls: 4` (pacing for the free plan's per-minute limit).
  - `RunLog.complete` = nothing queued; M4 will also require the report.
  - Run log counts describe that run only; a resumed run counts only what it processed. Use the week's updates + dropped files for "items checked" in M4.
  - The listing-date LLM fallback (TDD §7.3) was not needed: every listing either has dates or the article page dates are used.
- **Gotchas:**
  - Free-plan answers can take 30–60 s each; a 3-company week takes a few minutes.
  - `pypdf` was installed in the local `.venv` while testing PDFs; it can't read these PDFs and is **not** a dependency (not in requirements.txt).
  - Local `.env` created from `.env.example` (git-ignored); the owner pasted the Gemini key there.
- **Go/no-go (14 Dec 2026):** go. The owner checked the 3 kept summaries (2 Trade Republic PDFs, Revolut UK ATMs) against their sources: correct. No prompt changes needed.
- **Next:** Milestone 4 (weekly report).

## Milestone 2: Sources for all 16 companies (14 Dec 2026) ✅
- **Built:**
  - `config/companies.yaml`: every company's sources checked live on 14 Dec 2026. All 16 App Store IDs (Austrian store), 4 RSS/Atom feeds (bunq, Starling, eToro, PayPal), 11 newsroom listings (Revolut, N26, Monzo, Vivid, Trade Republic, Scalable, Bitpanda, flatexDEGIRO, Wise, Klarna, Raisin).
  - `radar/collect/base.py`: polite HTTP client (User-Agent, robots.txt + Crawl-delay, ≤ 1 req/s per host, Jina ≤ 1 per 3.5 s, retries with backoff), Jina Reader client, URL canonicalisation, date parsing (EN/DE month names, numeric, ISO, "10 Dec" without year), page-metadata dates, crude HTML → markdown.
  - `radar/collect/rss.py` (feed entries in the window; full text via Jina when the feed has only a teaser; stale-feed warning), `newsroom.py` (listing → article links → dates → article text), `appstore.py` (iTunes Lookup, version compare; returns the new snapshot, never writes).
  - `radar/collect/__init__.py`: `collect_company` / `collect_all` (4 in parallel, one failing source never stops the run, status ok/partial/failed).
  - New CLI command `python -m radar collect [--week] [--weeks N] [--company id] [--no-articles] [-v]`: dry collection, no LLM, no writes; prints the per-company table.
- **Tests:** 96 passing (35 new in `tests/test_collect.py`, on trimmed sample pages in `tests/fixtures/collect/`, fake network, no internet). `ruff check .` clean.
- **Live dry collection, week 2026-W50 (7–13 Dec):** 18 candidates. Revolut 1, N26 0, bunq 2, Monzo 2, Starling 1, Vivid 1, Trade Republic 3, Scalable 0 (listing failed), Trading 212 1, eToro 1, Bitpanda 1, flatexDEGIRO 0, Wise 0, Klarna 4, PayPal 1, Curve 0 (before the swap; Raisin: 1). The zeros for N26, flatexDEGIRO and Wise are real quiet weeks (their listings were read and dated; newest posts are older).
- **Deviations from the docs:**
  - **Jina Reader is the listing/article reader until milestone 6** (`fetch: firecrawl` uses Jina for now). Firecrawl client not written yet: it needs the key, comes with M6.
  - New config fields per newsroom: `article_pattern` (regex for article links), `date_position` (`inside`/`before`/`after` the link). New `fetch` values `http` (plain HTML listing: N26, Wise) and `none` (no usable newsroom: Trading 212).
  - **RSS list differs from PRD §6.1** ("Wise, bunq, Klarna"): Klarna has no feed (scraped listing instead); Wise's pr.co Atom feed is blocked by its robots.txt (`Disallow: /*.atom$`), so the Wise Central-Europe newsroom page (`newsroom.wise.com/en-CEU/`) is read instead. Feeds were found for Starling, eToro (company-updates category) and PayPal.
  - RSS full text is read through Jina Reader (clean text) instead of plain `httpx` (TDD §7.3).
  - Listing pages with no dates: newest links are opened and the article page date is used (Jina "Published Time", meta tags, else first date in the article). The Flash-Lite listing fallback (TDD §7.3) is left for M3, if still needed.
  - User-Agent points to a placeholder repo URL (`github.com/fintech-radar/fintech-radar`); set the real one in M6 (done).
- **Gotchas / open source issues (owner decisions needed):**
  - **Curve replaced by Raisin** (owner decision, 14 Dec 2026): Curve's blog and feed stopped on 24 Nov 2025 (Lloyds Banking Group acquisition). Raisin (DE, savings and investing marketplace, available in Austria): App Store `1515520813`; newsroom = German press page `raisin.com/de-de/presse/` (the Austrian `/de-at/presse/` is stale since 2025). Low volume: 3 press releases in Apr–May 2026, none since, so expect mostly App Store items. Its Austrian "Raisin News" page (`/de-at/raisin-blog-fortschritte-und-aenderungen/`) lists product changes but has no dates or per-item links, so the collectors can't use it; a "changelog page" collector (diff against a snapshot) would be needed. PRD §5 table and the mockup data updated.
  - Listing links with generic text ("Zur Mitteilung", "Read more") get a title from the URL slug until the article page is read.
  - **Trading 212:** no public newsroom or blog (`/press` is a contact page; site returns 403 to plain HTTP). App Store only.
  - **Scalable Capital:** newsroom is rendered by JavaScript and shows press coverage; neither Jina nor plain HTTP finds links. Re-test with Firecrawl in M6; until then App Store only.
  - **Vivid:** blog is now business-focused and lists very few posts (1 link found). App Store works.
  - **N26:** only the 3 newest press releases are in the page HTML (the rest load with JavaScript); fine for weekly runs, may be thin for the 4-week backfill → re-check with Firecrawl in M6.
  - bunq's feed has each release in several languages (NL/EN/ES…): duplicates to merge in dedupe (M3).
  - App Store: on the first run (no snapshot) every app released in the window is a candidate; snapshots are saved by the store step (M3).
  - Jina Reader without a key allows ~20 requests/minute; a full 16-company week took ~70 requests and ~4 minutes.
- **Owner setup:** Firecrawl account created (free plan, 14 Dec 2026); the key is kept by the owner and goes into the GitHub secret `FIRECRAWL_API_KEY` (and the local `.env`) in M6.
- **Owner setup:** AI Studio project "Fintech Radar" and its API key created (14 Dec 2026); key kept by the owner, goes into `.env` at the start of M3.
- **Next:** Milestone 3 (AI extraction on 3 companies). All owner setup before M3 is done.

## Milestone 1: Project skeleton (14 Dec 2026) ✅
- **Built:**
  - Folder structure from TDD §4: `config/`, `prompts/`, `radar/` (+ `collect/`), `templates/`, `web/`, `data/` (updates, dropped, reports, runs, snapshots/appstore), `tests/`, `.github/workflows/`. Modules for later milestones are one-line placeholders naming their milestone.
  - `config/settings.yaml` (TDD §5.2 as written) and `config/companies.yaml` with all 16 companies (name, category, home country, availability, why-monitored tag from the mockup, planned fetch mode). **All source fields are `null`**: URLs/RSS/App Store IDs are verified and filled in M2.
  - `radar/config.py`: strict pydantic validation of both files (topics must equal the PRD §7.4 list in order, unique company IDs, enums, URL format, one overload wait per retry).
  - `radar/models.py`: all TDD §6 formats: `Candidate`, `Extraction` (LLM output schema, §8.1), `Update`, `DroppedItem`, `ReportDoc` (+ sections, trends, deep dives), `RunLog`, `AppStoreSnapshot`; helpers `make_update_id`, `content_hash`, `normalize_text`.
  - `radar/weeks.py`: ISO weeks in Europe/Vienna (`Week.parse("last" | "current" | "2026-W50")`, bounds, labels like "7–13 Dec", `weeks_back(n)` for the backfill).
  - `radar/store.py`: data/ paths + atomic JSON writes. `radar/__main__.py`: CLI with the TDD §7.1 commands (unimplemented ones exit 2 naming their milestone).
  - `requirements.txt` pinned, `pyproject.toml` (ruff + pytest), `.gitignore` (`.env`, `site/`, `.venv/`), `.env.example`, MIT `LICENSE`, `.github/workflows/ci.yml` (ruff, config check, pytest on Python 3.12).
- **Tests:** 61 passing (`pytest`), `ruff check .` clean. Cover week math (Vienna conversion of late-Sunday UTC times, summer time, the 53-week year 2026, Monday-cron "last week"), every data format accepting good and rejecting bad data, config validation, atomic writes, CLI.
- **Deviations from the docs:**
  - Project lives at the root of this folder (next to the docs), not in a `fintech-radar/` subfolder; the GitHub repo name can still be `fintech-radar`.
  - Extra CLI command `python -m radar check` (validates config, prints companies and last week); CI runs it. The CI `build-site` step is added in M5 when it exists.
  - `ai_role` value is `self_service` (TDD) not `customer_self_service` (PRD §7.3).
  - Extra drop reasons set by code: `unverifiable`, `extract_failed`, `out_of_window`. `RunLog` has `complete` (for `--if-incomplete`) and `warnings`; `ReportDoc.model` may be `null` for code-only reports.
  - `availability` uses `UK` (as in the mockup) for "UK-only".
  - Ruff line length 110.
- **Gotchas:**
  - Only Python 3.14 is installed locally (venv in `.venv/`, git-ignored); CI uses 3.12 as the TDD says. Code avoids 3.13+ features.
  - Subtracting two Vienna-aware datetimes gives wall-clock time (ignores DST); convert to UTC to measure real durations.
  - Windows console prints en-dashes garbled; the CLI forces UTF-8 output.
  - Git set up locally (branch `main`, tag `m1`, LF line endings via `.gitattributes`). Repo-local author is a placeholder (`Fintech Radar <fintech-radar@localhost>`) so no personal email goes public; **in M6, before the first push, switch it to the owner's GitHub noreply address** and rewrite the author on earlier commits. The GitHub repo itself is created in M6.
- **Next:** Milestone 2 (sources for all 16 companies). 🧑 Owner: create the Firecrawl account during M2.

## Before the build (12–14 Dec 2026)
- **Docs approved:** [PRD.md](PRD.md), [UI-UX-REQUIREMENTS.md](UI-UX-REQUIREMENTS.md), [TDD.md](TDD.md), [IMPLEMENTATION-PLAN.md](IMPLEMENTATION-PLAN.md); clickable prototype in [mockup/](mockup/index.html) (preview server config in `.claude/launch.json`, port 8765).
- **Owner decisions:**
  - Product is general ("Fintech Radar"), 16 companies, no George baseline; topics mirror Erste's stated priorities (PRD §7.4).
  - Company cards show only name + update count (14 Dec, after mockup review).
  - **Gemini on the free plan** in a new AI Studio project "Fintech Radar" **without billing** → running cost €0; no web search (not on the free plan); retries + fallback model as in Mimmo (14 Dec, after reviewing the Mimmo docs).
  - Build method: one fresh session per milestone, executor + advisor, PROGRESS.md log (as in Mimmo).
- **Known facts carried over from Mimmo (Dec 2026):** `gemini-3.5-flash-lite` and fallback `gemini-3.1-flash-lite` confirmed on the live model list; free plan often answers 503 "high demand"; free-plan limits aren't published (reported: Flash-Lite ~500/day, Flash ~20/day; check AI Studio → Rate limit).
- **Owner setup status:** GitHub ✅ · Google AI Studio ✅ (project "Fintech Radar" + API key created 14 Dec 2026) · Firecrawl ✅ (created 14 Dec 2026, during M2).
- **Next:** Milestone 1 (project skeleton). Not started: owner asked to wait.
