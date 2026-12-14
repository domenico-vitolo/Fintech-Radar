# Fintech Radar: Technical Design Document

| | |
|---|---|
| **Status** | Draft for build (v1), rev. 2: Gemini free plan |
| **Date** | 14 December 2026 |
| **Related** | [PRD.md](PRD.md) (what and why) · [UI-UX-REQUIREMENTS.md](UI-UX-REQUIREMENTS.md) (look and behavior) · [mockup/](mockup/index.html) (approved prototype) |
| **Audience** | The builder (Claude Code) and anyone reading the public repo |

This document defines **how Fintech Radar is built**: architecture, components, data, prompts, automation, testing and operations. The PRD decides scope; this document decides implementation.

---

## 1. Goals and constraints

| Constraint | Consequence for the design |
|---|---|
| Owner writes no code; must keep running unattended | No servers, no database, no build toolchain for the front end; one scheduled workflow; failures isolated and visible |
| Running cost €0: Gemini **free plan** in a separate no-billing project (as in Mimmo) | Fits the free daily limits: cheap model for volume work, deterministic code wherever possible, only new content sent to the LLM, per-run call cap, retries + fallback model for "high demand" errors |
| ~10 hours to v1 | Small codebase (one Python package + static site), reuse the approved mockup as the front end |
| Credibility: AI must not invent facts | Report prose may only reference stored updates by ID; numbers computed in code, never by the LLM |
| Public repo | No secrets in code; keys only in GitHub Actions secrets |
| Scope freeze after v1 | Config-driven (companies, models, limits in YAML) so changes need no code |

**Non-goals (v1):** real-time monitoring, user accounts, a database, a JS framework, help-center or Google Play monitoring, chat.

## 2. Architecture overview

```
                    GitHub Actions (cron: Mondays)          GitHub repo (public)
                  ┌──────────────────────────────────┐     ┌───────────────────────┐
 Public sources   │ 1 Collect                         │     │ config/   companies,  │
 ─────────────►   │   RSS · Firecrawl · iTunes ·      │◄────┤           settings    │
 newsrooms, RSS,  │   (backfill = same, 4 weeks)      │     │ prompts/              │
 App Store        │ 2 Dedupe   (code)                 │     │ data/     JSON store  │◄─┐
                  │ 3 Extract + classify (Flash-Lite) │     └───────────────────────┘  │
                  │ 4 Filter   (rules + LLM verdict)  │                                │
                  │ 5 Store    (JSON, committed)      ├── commit data/ ────────────────┘
                  │ 6 Metrics  (code)                 │
                  │ 7 Write report (Flash, cites IDs) │
                  │ 8 Render   HTML (Jinja) + PDF     │
                  │ 9 Build site + deploy             ├── deploy ──► GitHub Pages (public site)
                  └──────────────────────────────────┘
```

**Key principle:** the LLM does two narrow jobs, (a) turn a page of text into a structured, classified record and (b) write prose that references record IDs. Everything else (fetching, deduplication, dates, counts, metrics, charts, links, rendering) is ordinary code.

## 3. Technology choices

| Area | Choice | Why |
|---|---|---|
| Language | **Python 3.12** | Best library support for scraping, feeds and the Gemini SDK; one language for the whole pipeline |
| LLM SDK | `google-genai` (official) | Structured output via JSON schema (`response_json_schema`), `thinking_level: minimal` for extraction, token usage metadata. Same settings proven in Mimmo (REST + `responseJsonSchema`) |
| Models | **`gemini-3.5-flash-lite`** (extract; fallback `gemini-3.1-flash-lite`), **Gemini Flash latest stable** (report; fallback Flash-Lite), free plan | PRD §10. Flash-Lite IDs confirmed live in Mimmo (Dec 2026); the Flash ID is checked against the live model list at build. All IDs live in `config/settings.yaml` |
| Scraping | **Firecrawl** REST API (`/v2/scrape`) → fallback **Jina Reader** (`r.jina.ai`) | JS rendering + bot protection; free tiers fit volume |
| Feeds | `feedparser` | Robust RSS/Atom parsing |
| HTTP | `httpx` + `tenacity` (retries with backoff) | Timeouts and retries in one place |
| Validation | `pydantic` v2 | One schema for LLM output, storage and site data |
| Fuzzy matching | `rapidfuzz` | Cheap duplicate detection across sources |
| Templates | `jinja2` | Report HTML and static pages |
| PDF | **Playwright (Chromium)** `page.pdf()` | Same HTML as the web report; supports print CSS, headers/footers, working links |
| Front end | **Vanilla HTML/CSS/JS**, Chart.js 4, Lucide icons, all vendored | No build step; the approved mockup becomes the production front end |
| Scheduler / CI | **GitHub Actions** | Free, cron + manual trigger, secrets |
| Hosting | **GitHub Pages** via `actions/deploy-pages` | Free, public, deploys from the workflow |
| Storage | **JSON files in `data/`**, committed by the workflow | Versioned history, no database, inspectable in the repo |

## 4. Repository layout

```
fintech-radar/
├── config/
│   ├── companies.yaml          # 16 companies: sources, tags (PRD §5)
│   └── settings.yaml           # models, free-plan limits, schedule window, topics
├── prompts/
│   ├── extract.md              # classify + summarize one item
│   └── report.md               # write report prose, cite update IDs
├── radar/                      # Python package
│   ├── __main__.py             # CLI entry: python -m radar ...
│   ├── config.py               # load + validate YAML
│   ├── models.py               # pydantic schemas (§6)
│   ├── weeks.py                # ISO week helpers, Europe/Vienna time
│   ├── collect/
│   │   ├── rss.py
│   │   ├── newsroom.py         # Firecrawl / Jina listing + article fetch
│   │   └── appstore.py         # iTunes Lookup + snapshots
│   ├── dedupe.py
│   ├── llm.py                  # Gemini client, retries, fallback model, call cap, usage log
│   ├── extract.py              # candidates → Update records
│   ├── store.py                # read/write data/ (atomic writes)
│   ├── metrics.py              # all numbers for dashboard + report
│   ├── report.py               # LLM prose → validated ReportDoc
│   ├── render.py               # Jinja → HTML; Playwright → PDF
│   ├── site.py                 # assemble site/ folder
│   └── pipeline.py             # orchestrates one run
├── templates/                  # Jinja: report.html.j2, page shells, pdf.css
├── web/                        # static front end (from mockup): index.html, app.js, styles.css, vendor/
├── data/                       # committed by the workflow (§6.5)
├── tests/                      # pytest + fixtures (recorded pages, fake LLM)
├── .github/workflows/
│   ├── weekly.yml              # cron + manual run + deploy
│   └── ci.yml                  # tests on every push
├── requirements.txt            # pinned versions
├── README.md
└── LICENSE                     # MIT
```

`site/` is a build output and is not committed.

## 5. Configuration

### 5.1 `config/companies.yaml` (one entry per company)
```yaml
- id: revolut
  name: Revolut
  category: neobank            # neobank | broker | platform
  home_country: "UK / LT"
  availability: AT             # AT | EU | UK
  why_monitored: "Biggest Austrian growth"
  sources:
    newsroom:
      listing_url: https://www.revolut.com/news/
      fetch: firecrawl          # rss | firecrawl | jina
    rss_url: null
    app_store_id: 932493382
```
All URLs and App Store IDs are verified during the build (PRD §16) and stored here; **adding a company = adding one entry**.

### 5.2 `config/settings.yaml`
```yaml
models:
  extract: gemini-3.5-flash-lite      # confirmed live (Mimmo, Dec 2026)
  extract_fallback: gemini-3.1-flash-lite
  report:  gemini-flash-latest        # placeholder: set to the stable Flash ID from the live model list at build
  report_fallback: gemini-3.5-flash-lite
  thinking_level_extract: minimal
run:
  timezone: Europe/Vienna
  backfill_weeks: 4
  max_articles_per_company: 15        # per run
  max_firecrawl_pages_per_run: 200
  request_timeout_s: 30
limits:                               # Gemini free plan (separate no-billing project)
  max_extract_calls_per_run: 300      # well below the ~500/day Flash-Lite limit
  max_report_calls_per_day: 10        # well below the ~20/day Flash limit
  retries_on_overload: 2              # 503 "high demand": short waits, then fallback model
  overload_wait_s: [10, 30]
topics: [investing_wealth, ai_assistance, platform_everyday, financial_health,
         payments, young_customers, trust_security, market_moves]   # PRD §7.4 order
```

## 6. Data model

All schemas are pydantic models in `radar/models.py`; JSON files are their serialized form.

### 6.1 `Candidate` (internal, not stored long-term)
| Field | Type | Notes |
|---|---|---|
| `company` | str | company id |
| `source_type` | enum | `rss` · `newsroom` · `app_store` |
| `url` | str | canonical URL (tracking params stripped) |
| `title` | str | |
| `published` | date \| null | from feed/page metadata, or App Store `currentVersionReleaseDate` |
| `text` | str | cleaned markdown, truncated to 12k chars |
| `content_hash` | str | sha256 of normalized text |

### 6.2 `Update` (stored; PRD §7.3)
```json
{
  "id": "revolut-2026-12-08-3f9a1c",
  "company": "revolut",
  "date": "2026-12-08",
  "week": "2026-W50",
  "type": "ai_feature",
  "title": "…",
  "summary": "…",
  "topics": ["ai_assistance", "financial_health"],
  "pricing_direction": null,
  "ai_role": "self_service",
  "markets": ["AT", "EU"],
  "source_url": "https://…",
  "source_type": "newsroom",
  "also_seen_in": ["https://…"],
  "confidence": "high",
  "model": "gemini-3.5-flash-lite",
  "extracted_at": "2026-12-14T05:03:11Z"
}
```
- `id` = `{company}-{date}-{first 6 of sha256(url)}`: stable across re-runs.
- Enums: `type` ∈ `product_launch | ai_feature | pricing_change | ux_change`; `ai_role` ∈ `replaces_human | supports_human | self_service | null`; `confidence` ∈ `high | medium | low`.
- Validators: 1–2 topics from the configured list; `pricing_direction` only for pricing changes; `ai_role` only for AI features; `date` within the run window; summary ≤ 300 characters.

### 6.3 `ReportDoc` (stored; source of the report HTML/PDF)
```json
{
  "number": 4, "week": "2026-W50", "period": {"from": "2026-12-07", "to": "2026-12-13"},
  "published_at": "2026-12-14T05:09:40Z",
  "metrics": { "...computed in code, see §9..." },
  "sections": {
    "executive_summary": [{"text": "…", "update_ids": ["revolut-…"]}],
    "ai_tracker_analysis": [{"text": "…", "update_ids": ["…"]}],
    "deep_dives": [{"topic": "investing_wealth", "paragraphs": [{"text": "…", "update_ids": ["…"]}]}],
    "quiet_topics": ["young_customers", "market_moves"],
    "trends": [{"text": "…", "update_ids": ["…", "…"], "company_count": 3}],
    "incumbent_implications": [{"text": "…", "update_ids": ["…"]}]
  },
  "model": "gemini-flash-latest"
}
```
Every prose block carries `update_ids`. The renderer turns them into "↗" source links (§10.1).

### 6.4 `RunLog` (stored)
Week, start/end time, mode (`weekly` / `backfill` / `rerun`), per-company status (`ok` / `partial` / `failed` + error), counts (`candidates`, `new`, `kept`, `dropped` by reason), Firecrawl credits used, LLM calls and tokens per model (incl. fallback uses and overload waits), report generated (bool). Cost is €0 on the free plan; tokens are logged so a paid-plan cost can be estimated if ever needed.

### 6.5 Files in `data/`
```
data/
├── updates/2026-W50.json         # list[Update] for that week
├── dropped/2026-W50.json         # dropped candidates + reason (audit trail, "checked vs kept")
├── reports/2026-W50.json         # ReportDoc
├── runs/2026-W50.json            # RunLog (overwritten by re-runs, previous kept in git history)
├── seen.json                     # url → content_hash (dedupe across runs)
└── snapshots/appstore/revolut.json  # last seen version + notes, per company
```
The site build derives `site/data/updates.json` (all updates, compact) and `site/data/meta.json` (companies, last run, totals) from these.

## 7. Pipeline

### 7.1 CLI
```
python -m radar run --week last            # weekly mode (default in cron)
python -m radar run --week 2026-W50        # re-run a specific week (idempotent)
python -m radar backfill --weeks 4         # one-time launch backfill → reports #1–#4
python -m radar build-site                 # rebuild site/ from data/ (no network)
python -m radar run --dry-run --fixtures   # offline test with recorded pages + fake LLM
```
"Week" = ISO week, Monday 00:00 to Sunday 23:59 **Europe/Vienna**.

### 7.2 Steps
| # | Step | Implementation | LLM? |
|---|---|---|---|
| 1 | **Collect** | Per company, in parallel (max 4 at once), each wrapped in try/except: RSS entries in window · newsroom listing scraped → article links + dates extracted (see §7.3) → new articles scraped · iTunes Lookup (`country=at`) compared with snapshot. Backfill = same sources with a 4-week window | Only for listing pages without parsable dates |
| 2 | **Dedupe** | Drop URLs in `seen.json` with the same content hash; within the run merge candidates of the same company whose titles match ≥ 85 (`rapidfuzz.token_set_ratio`) or whose URLs match; keep the best source (newsroom > rss > app_store), others go to `also_seen_in` | No |
| 3 | **Extract + classify** | One Flash-Lite call per candidate with JSON-schema output (§8.1); temperature 0 | Yes |
| 4 | **Filter** | Keep only `relevant=true` items with a customer-facing type; hard rules first (e.g. App Store notes matching "bug fixes"/"improvements" only → drop without LLM); log dropped with reason | Verdict comes from step 3 |
| 5 | **Store** | Validate → append to `updates/{week}.json`; update `seen.json`, snapshots, `dropped/` | No |
| 6 | **Metrics** | Compute all numbers (§9) | No |
| 7 | **Write report** | One Flash call with the week's updates + metrics + previous week's counts; JSON-schema output; validated (§8.2) | Yes |
| 8 | **Render** | Jinja → `report.html`; Playwright → `report.pdf` | No |
| 9 | **Build + deploy** | `site.py` assembles `site/`; workflow commits `data/` and deploys Pages | No |

### 7.3 Collect details
- **RSS** (Wise, bunq, Klarna): entries with `published` inside the window; fetch the full article with plain `httpx` (fallback Firecrawl) if the feed only has a teaser.
- **Newsroom listing** (others): Firecrawl `scrape` with `formats: ["markdown","links"]`, `onlyMainContent: true`. Dates are parsed with code first (`<time>` tags, ISO dates and "8 December 2026"-style patterns next to links). Only when no dates are found does a small Flash-Lite call return `[{url, title, date}]` from the listing markdown. Articles in the window and not in `seen.json` are scraped (max `max_articles_per_company`).
- **Fallback chain** per URL: Firecrawl → Jina Reader → mark company `partial`.
- **App Store:** `GET https://itunes.apple.com/lookup?id={id}&country=at`. If `version` differs from the snapshot and `currentVersionReleaseDate` is in the window → candidate with `releaseNotes` as text. Snapshot updated every run, so history builds up week by week.
- **Backfill:** no web search (Google Search grounding isn't on the free plan). The same collectors run with a 4-week window; listing pages and RSS feeds normally show a month of posts. If a listing shows fewer, its next page is fetched (`?page=2`-style pagination, configured per company where needed). App Store history can't be backfilled (Apple only returns the latest version), so App Store items start with the first weekly run.
- **Politeness:** `urllib.robotparser` check before plain-HTTP fetches; identifiable User-Agent (`FintechRadar/1.0 (+repo URL)`); ≤ 1 request/second per domain; weekly cadence only.

### 7.4 Idempotency and re-runs
A run for a week can be repeated safely: updates are keyed by stable `id`, files for that week are rewritten, `seen.json` only grows. The report number is derived from the week's position in `data/reports/` (first report = #1), so re-running a week keeps its number.

## 8. LLM design

### 8.1 Extraction (`prompts/extract.md`, Flash-Lite)
- **Input:** company name, category, source type, URL, published date, cleaned text (≤ 12k chars), the topic list with definitions, the keep/drop rules (PRD §7.2 step 4).
- **Output schema** (`response_schema` = pydantic model):
  `relevant: bool`, `drop_reason: enum|null` (`marketing`, `hiring`, `funding`, `partnership_no_customer_impact`, `bugfix`, `not_customer_facing`, `out_of_scope`), `type`, `title` (≤ 90 chars), `summary` (≤ 300 chars, factual, own words), `topics` (1–2), `pricing_direction`, `ai_role`, `markets`, `confidence`, `evidence_quote` (≤ 25 words copied from the text).
- **Grounding check (code):** `evidence_quote` must appear in the source text (normalized match). If not → `confidence=low`; if it's also missing on retry → dropped with reason `unverifiable`.
- **Rules in the prompt:** use only the provided text; no outside knowledge; if the date or the customer impact isn't stated, say so via `confidence`; English output.
- Temperature 0; one retry on invalid JSON or schema error, then skip and log.

### 8.2 Report writing (`prompts/report.md`, Flash)
- **Input:** the week's `Update` list (id, company, type, title, summary, topics, ai_role, pricing_direction), the metrics object, previous week's counts, the topic order, the quiet-topic rule (deep dive only if ≥ 2 updates), section instructions and tone rules (UI-UX §11).
- **Output schema:** `ReportDoc.sections` (§6.3). The model **never outputs numbers it computed itself** for the metrics section and **never outputs URLs**. It references `update_ids` only.
- **Validation (code):**
  1. every `update_id` exists in this week's updates; unknown IDs are removed, and a block left with none is dropped;
  2. every block has ≥ 1 ID; trends need ≥ 2 IDs from ≥ 2 different companies;
  3. deep dives only for topics with ≥ 2 updates; quiet topics recomputed in code;
  4. any digit sequences in prose that contradict the metrics are flagged in the run log (warning only).
- One retry with the validation errors fed back; if it still fails, the report is published with the code-generated sections only (metrics, tables, appendix) and a note "Analysis unavailable this week".

### 8.3 Quiet weeks
Zero kept updates → no Flash call; the report contains metrics ("187 items checked, all filtered out") and the quiet-week message from UI-UX §5.6.

### 8.4 Free-plan limits, overload and fallback (pattern from Mimmo)
- **Separate project:** the API key comes from a new AI Studio project "Fintech Radar" with **no billing**, so it can't be charged and has its own daily limits (Mimmo's are untouched).
- **Overload (503 "high demand"):** wait 10 s, then 30 s; if it still fails, the same request goes to the fallback model (`extract_fallback` / `report_fallback`). Fallback use is logged per item.
- **Daily limit reached (429 / `RESOURCE_EXHAUSTED`):** extraction stops; remaining candidates are logged as `queued` (not dropped). Because finished items are skipped on re-run (`seen.json`), **re-running the same week resumes where it stopped**. If the report call itself hits the limit, the report step is retried by the catch-up run (§11.1).
- **Call cap:** `max_extract_calls_per_run` keeps every run well inside the daily allowance, and the report call always has room.
- **Usage log:** calls, tokens and fallback uses per model go to the RunLog and the job summary. Running cost: **€0**.
- **Expected volume:** weekly ≈ 100–200 Flash-Lite calls + 1 Flash call; backfill ≈ 400 + 4, which the backfill command spreads automatically: if the limit is hit, it stops cleanly and finishes on a second run the next day.

## 9. Metrics (computed in `metrics.py`)
| Metric | Definition |
|---|---|
| Updates this week | count of kept updates with `week = W` |
| Δ vs last week | count(W) − count(W−1) |
| AI features tracked | count of `ai_feature` since the first report |
| Pricing changes | count of `pricing_change` in W |
| Items checked | candidates after dedupe in W |
| Filtered out | items checked − kept (by drop reason) |
| By company / type / topic | group counts for W, and per week for charts |
| Most active companies | top 5 by count in W |
| Companies active | distinct companies with ≥ 1 update in W |
| AI role split | counts of `ai_role` among AI features in W |

The same module produces the dashboard's `meta.json` totals, so the dashboard and the report always agree.

## 10. Rendering and site

### 10.1 Report HTML
`templates/report.html.j2` renders a `ReportDoc` + metrics + updates. Each prose block's `update_ids` become inline "↗" links to `source_url` (multiple IDs → multiple links). Tables (types, most active, AI tracker, pricing, appendix) are rendered from data, not from LLM text. Layout follows UI-UX §3.3 (sticky contents, 68ch serif column).

### 10.2 PDF
Playwright opens the rendered report file, emulates `print` media, waits for fonts and charts, then `page.pdf(format="A4", print_background=True, display_header_footer=True)` with header (report title) and footer (page N / total + disclaimer). Print CSS per UI-UX §10. Target < 2 MB. Fonts are vendored (woff2) so the PDF doesn't depend on Google Fonts at build time.

### 10.3 Static site (`site/`)
```
site/
├── index.html              # Overview (filters + charts + feed; JS reads data/updates.json)
├── companies.html
├── about.html
├── reports/index.html      # archive
├── reports/2026-W50.html   # one page per report
├── reports/2026-W50.pdf
├── data/updates.json, meta.json
└── assets/ styles.css, app.js, vendor/ (chart.js, lucide), fonts/
```
- Built from the approved mockup: the mockup's CSS and components are kept; sample data is replaced by `data/*.json`; routes become real files (instead of `#/` hash routes) so reports have clean URLs.
- **Filters in the query string** (`index.html?market=AT&topic=payments`), read/written with `URLSearchParams` and `history.replaceState`.
- `<meta name="robots">` is **not** set to noindex (site is public by decision); Open Graph tags give a clean link preview (title + one-line description).
- `.nojekyll` file so GitHub Pages serves everything as is.

## 11. Automation (GitHub Actions)

### 11.1 `weekly.yml`
```yaml
on:
  schedule:
    - cron: "0 5 * * 1"    # main run: Mondays 05:00 UTC = 06:00 Vienna (CET); 07:00 in summer time
    - cron: "0 11 * * 1"   # catch-up: Mondays 11:00 UTC; exits at once if this week's run is complete
  workflow_dispatch:
    inputs:
      mode:  {type: choice, options: [weekly, backfill, rerun], default: weekly}
      week:  {type: string, required: false}   # e.g. 2026-W50 for rerun
permissions: {contents: write, pages: write, id-token: write}
concurrency: {group: radar, cancel-in-progress: false}
jobs:
  run:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - checkout
      - setup-python 3.12 (pip cache)
      - pip install -r requirements.txt
      - playwright install --with-deps chromium (cached)
      - python -m radar run|backfill …        # env: GEMINI_API_KEY, FIRECRAWL_API_KEY from secrets
      - python -m radar build-site
      - commit data/ as github-actions[bot] (skip if no changes) and push
      - write job summary (per-company status table, LLM calls, fallback uses)
      - upload-pages-artifact (site/) → deploy-pages
```
- **Catch-up run:** the 11:00 run calls `python -m radar run --week last --if-incomplete`. If the RunLog shows the week complete, it exits in seconds; otherwise it resumes (free-plan limit or "high demand" earlier that morning).
- **DST note:** GitHub cron is UTC-only. 05:00 UTC means 06:00 in winter and 07:00 in summer in Vienna; acceptable and documented.
- **Partial failure:** the job succeeds if the report was produced, even if some companies failed (shown in the run status line). It fails (red) only if nothing could be produced; then the previous site stays live.
- **Notifications:** GitHub emails the repo owner on failed workflow runs (default setting).
- **Scheduled-workflow caveat:** GitHub disables cron workflows after 60 days without repo activity. The weekly data commit counts as activity, so this won't trigger while it runs.

### 11.2 `ci.yml`
On every push/PR: lint (`ruff`), `pytest` (offline, fixtures + fake LLM), and `python -m radar build-site` on fixture data to catch template errors.

### 11.3 Secrets
| Secret | Used by | Set by |
|---|---|---|
| `GEMINI_API_KEY` | `llm.py` | Owner, in repo Settings → Secrets and variables → Actions |
| `FIRECRAWL_API_KEY` | `collect/newsroom.py` | Owner |

Keys are read from environment variables only and never logged; `httpx` request logging redacts headers. Workflows triggered from forks don't receive secrets (GitHub default).

## 12. Error handling

| Failure | Behavior |
|---|---|
| One source/company fails (HTTP error, timeout, 403) | Retry 2× with backoff → fallback fetcher → company marked `partial`/`failed` in RunLog; run continues |
| Listing page structure changed (no links found) | Company marked `failed: no_articles_found`; warning in job summary |
| LLM invalid JSON / schema error | One retry, then item skipped (`extract_failed`) |
| Gemini "high demand" (503) | 2 short retries → fallback model → item `queued` if still failing |
| Gemini daily limit (429) | Extraction stops; remaining items `queued`; report from what exists, or left for the catch-up run; re-running the week resumes |
| Gemini API down | Same as daily limit; job marked failed only if 0 updates and errors > 0 |
| Call cap reached | Remaining candidates `queued`; report still written |
| Report validation fails twice | Publish code-only sections + "Analysis unavailable this week" |
| PDF render fails | Web report still published; PDF link hidden; warning logged |
| Deploy fails | Data still committed; next run redeploys |

## 13. Security and compliance
- Public sources only; robots.txt respected for direct fetches; low request rate; identifiable User-Agent.
- Store only short summaries, titles and URLs, never full article text in the repo. (Raw text lives only in memory during a run.)
- No personal data is collected.
- All front-end libraries and fonts vendored and served from the same origin; strict Content-Security-Policy meta tag (`default-src 'self'`); external links `rel="noopener noreferrer"`.
- Dependencies pinned in `requirements.txt`; Dependabot alerts on.
- Disclaimer rendered by the template on every page, report and PDF (UI-UX §11), so it can't be forgotten.

## 14. Testing

| Level | What | How |
|---|---|---|
| Unit | Week math (Vienna timezone, ISO weeks), URL canonicalization, date parsing, dedupe merge, metrics, report validator (unknown IDs, trends rule, quiet topics) | `pytest`, pure functions |
| Contract | Extraction and report schemas accept good and reject bad LLM outputs | Recorded JSON fixtures |
| Integration (offline) | Full pipeline on 3 recorded companies with a **fake LLM** returning fixture JSON → updates, report, HTML, PDF, site | `python -m radar run --dry-run --fixtures` in CI |
| Live smoke test | Real run on 2–3 companies for last week before the backfill | Manual `workflow_dispatch` (or local with the key in a git-ignored `.env`), check calls and output; ≤ ~30 Gemini calls so the daily allowance stays free for the backfill |
| Human review | Owner reads Reports #1–#4; every exec-summary item and trend checked against its source | Checklist in README (PRD DoD #1) |
| UI | UI-UX §13 acceptance checklist at 375/768/1024/1440 px, keyboard walkthrough, contrast check | Browser pane |

## 15. Build plan (maps to PRD §14)

| # | Milestone | Done when |
|---|---|---|
| 1 | Repo skeleton, config, models, week helpers, tests scaffold | `pytest` green, CI running |
| 2 | Collectors (RSS, Firecrawl/Jina, iTunes) + verified `companies.yaml` | Dry collection for all 16 lists candidates for last week |
| 3 | Extraction + filter + store | Live smoke test on 3 companies produces valid updates |
| 4 | Metrics + report writer + validator | Report JSON for last week passes validation |
| 5 | Rendering: report HTML + PDF; site from mockup | Site builds locally from data |
| 6 | Workflow + secrets + Pages | Manual run deploys the site |
| 7 | Backfill 4 weeks; owner review; fixes | Reports #1–#4 approved |
| 8 | README; schedule on | PRD Definition of Done met; scope frozen |

**Owner actions (outside code):** in Google AI Studio (already used for Mimmo) create a **new project "Fintech Radar" without billing** and an API key; create a Firecrawl account (free, no card); create the GitHub repo and add the two secrets; enable GitHub Pages ("GitHub Actions" as source). Each step guided.

## 16. Risks and open technical items
| Item | Plan |
|---|---|
| Exact Gemini Flash model ID; free-plan limits not published by Google | Flash-Lite IDs already confirmed (Mimmo); check the Flash ID on the live model list and the limits on AI Studio's rate-limit page at milestone 3. IDs only in `settings.yaml` |
| Newsroom URLs / App Store IDs for 16 companies | Verify one by one in milestone 2; RSS availability as researched (Wise, bunq, Klarna) |
| Listing pages without dates | Code parsing first, LLM listing extraction as fallback; worst case use article page dates |
| Firecrawl free-tier limit (1,000 credits/month) | Max 200 pages/run cap; backfill estimated ~350 credits; Jina fallback |
| Free plan: frequent "high demand" errors (seen in Mimmo), limits may shrink, Google may use inputs for training | Retries + fallback model + catch-up run; inputs are public news (training use accepted); switching the project to paid is a billing change only (≈ €3–6 for two months) |
| GitHub cron delays (can start minutes late under load) | Irrelevant for a weekly report; status line shows actual run time |

## 17. Appendix: dependency list (initial)
`google-genai`, `httpx`, `tenacity`, `feedparser`, `pydantic>=2`, `pyyaml`, `jinja2`, `rapidfuzz`, `python-dateutil`, `playwright`, `pytest`, `ruff`. Front end: Chart.js 4.4, Lucide 0.460, Inter and Source Serif 4 (woff2), all vendored. Exact versions pinned at milestone 1.
