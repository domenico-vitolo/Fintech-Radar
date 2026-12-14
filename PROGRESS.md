# Fintech Radar: Progress Log

Updated at the end of every milestone (see [IMPLEMENTATION-PLAN.md](IMPLEMENTATION-PLAN.md)). Newest entry on top. Each entry: what was built, deviations from the docs, gotchas, owner decisions.

---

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
  - User-Agent points to a placeholder repo URL (`github.com/fintech-radar/fintech-radar`); set the real one in M6.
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
