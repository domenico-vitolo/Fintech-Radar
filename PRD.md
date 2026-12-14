# Fintech Radar: Product Requirements Document

| | |
|---|---|
| **Status** | Approved for build (v1), rev. 2: topic taxonomy |
| **Date** | 13 December 2026 |
| **Owner** | Project author (independent personal project) |
| **Build** | Claude Code (owner writes no code) |
| **Related** | UI/UX Requirements Document (to be written) |

---

## 1. Summary

Fintech Radar is an autonomous research agent. Every week it monitors public sources from 16 European neobanks, neo-brokers and digital platforms. It extracts customer-facing changes (product launches, AI features, pricing changes, UX changes), filters out noise, and publishes:

- a **detailed weekly report** (web page + PDF), and
- a **public dashboard** with filters, charts, an update feed and a report archive.

It is a portfolio project. It shows hands-on use of AI agents and of competitive analysis, aimed at digital-platform and product roles such as the *Internship Digital Platforms* at Erste Bank Oesterreich (George). It is intentionally general, so it can be shown in any application.

## 2. Problem

Product teams in banking need to know what neobanks, neo-brokers and new digital players are shipping. Today that means:

- manually visiting each competitor's blog, newsroom and app store page, every week;
- reading everything, including a lot of marketing, hiring and funding noise;
- writing summaries by hand.

This is slow and repetitive, and it doesn't cover everything: updates get missed and nobody tracks trends over time.

**Hypothesis:** an AI agent can do the checking, reading, filtering and summarizing automatically, and give a product team a reliable, sourced weekly picture of the market.

## 3. Users and success

### 3.1 Personas
| Persona | Need | What they do with Fintech Radar |
|---|---|---|
| **Product manager / strategy analyst at a bank** (primary, simulated) | Stay current on competitors without hours of manual reading | Reads the weekly report, filters the feed by segment, uses findings in decisions |
| **Recruiter / hiring manager** (actual audience) | Judge in about 5 minutes whether the candidate can apply AI to real product problems | Opens the dashboard link, reads the latest report, looks at the repo |

### 3.2 Success criteria
Within about 5 minutes, a reviewer:
1. understands the problem and sees that the agent solves it automatically;
2. reads at least one concrete, well-sourced insight from a report;
3. sees that it runs on its own every week (dates, run history);
4. wants to discuss it in an interview.

**Design principle:** simple but powerful. It sits between a real internal tool and a demo, with few features, each of them robust.

## 4. Scope

### 4.1 In scope (v1)
- Monitoring of 16 companies (§5) from three source types (§6).
- Weekly automated pipeline with an initial 4-week backfill (§7).
- Weekly report, web + PDF (§8).
- Public dashboard (§9).
- Public GitHub repo with README (§12).

### 4.2 Out of scope (v1, stated as known limitations)
- Help-center monitoring (too large, fragile change detection).
- Google Play release notes (no free official source).
- Company logos, any bank's branding, comparisons against a specific "baseline" bank.
- Login, user accounts, chat with the agent, notifications/email.
- Real-time monitoring; the cadence is weekly only.
- A "hours of manual work saved" metric. Removed on purpose because it can't be measured honestly.

### 4.3 Scope freeze
Once the Definition of Done (§13) is met, the scope is **frozen**. The only changes after that are fixes when a run fails. No new features, to avoid breaking a working product.

## 5. Monitored companies

16 companies in three categories. Each one is stored as a single entry in a configuration file (`companies.yaml`), so adding or removing a company needs no code changes.

| Category | Company | Home country | Market availability |
|---|---|---|---|
| Neobank | Revolut | UK / LT | 🇦🇹 Austria |
| Neobank | N26 | DE | 🇦🇹 Austria |
| Neobank | bunq | NL | 🇦🇹 Austria |
| Neobank | Monzo | UK | UK-only |
| Neobank | Starling | UK | UK-only |
| Neobank | Vivid | DE | 🇦🇹 Austria |
| Neo-broker | Trade Republic | DE | 🇦🇹 Austria |
| Neo-broker | Scalable Capital | DE | 🇦🇹 Austria |
| Neo-broker | Trading 212 | UK / BG | 🇦🇹 Austria |
| Neo-broker | eToro | IL / CY | 🇦🇹 Austria |
| Neo-broker | Bitpanda | AT | 🇦🇹 Austria |
| Neo-broker | flatexDEGIRO | DE | 🇦🇹 Austria |
| Digital platform | Wise | UK | 🇦🇹 Austria |
| Digital platform | Klarna | SE | 🇦🇹 Austria |
| Digital platform | PayPal | US | 🇦🇹 Austria |
| Digital platform | Raisin | DE | 🇦🇹 Austria |

Before launch, the build step checks the availability and home-country values against official sources and corrects them where needed.

**Config fields per company:** `name`, `category`, `home_country`, `availability` (AT / EU / UK-only), `why_monitored` (short tag), `newsroom_url`, `rss_url` (optional), `app_store_id`.

## 6. Data sources

| # | Source | Method | Used for |
|---|---|---|---|
| 1 | Official blog / newsroom | **RSS** where available (Wise, bunq, Klarna); otherwise **Firecrawl** scrape of the listing page plus new article pages | Weekly + backfill |
| 2 | Apple App Store release notes | **iTunes Lookup API** (free, no key; only the latest version, so a snapshot is stored each week to build up history) | Weekly |

Known facts from the technical check (12 Dec 2026):
- Revolut blocks plain HTTP requests (403), so it needs Firecrawl.
- Monzo's RSS feed is stale (2019); scrape the blog instead.
- Firecrawl's free tier (1,000 credits/month) covers the expected ~300–500 pages/month. Jina Reader (`r.jina.ai`) is the free fallback.
- **No web search.** Google Search grounding isn't available on Gemini's free plan, and it isn't needed: newsroom listing pages and RSS feeds already cover the 4-week backfill window.

**Rules**
- Use public pages only. Respect robots.txt and the sites' terms. Keep request volume low (weekly).
- Each run only sends **new or changed** pages to the LLM, to keep cost down.
- Every stored update keeps its **source URL** and **publication date**.

## 7. Pipeline

### 7.1 Schedule
- **Weekly run:** every **Monday 06:00 Europe/Vienna**, via GitHub Actions cron. Covers the previous Monday to Sunday.
- **Initial backfill (one-time, at launch):** processes the **last 4 completed weeks**, producing Weekly Reports #1–#4. #4 covers the most recent week.
- A manual "Run now" trigger (`workflow_dispatch`) is available for re-runs and fixes.

### 7.2 Steps
1. **Collect:** fetch RSS, scrape newsrooms (Firecrawl) and pull App Store data for every company. The backfill uses the same sources over a 4-week window.
2. **Deduplicate:** drop items already stored (by URL and content hash) and merge the same news found in several sources.
3. **Extract and classify** (Gemini 3.5 Flash-Lite): for each candidate item, produce structured JSON (§7.3).
4. **Filter (noise rule):** keep the item **only if it is a customer-facing change**:
   - ✅ Keep: new feature, new product, pricing or fee change, AI capability, UX/customer-journey change.
   - ❌ Drop: marketing campaigns, hiring news, funding rounds (unless tied to a product change), partnerships with no customer impact, "bug fixes and improvements".
   - Dropped items are counted (and kept in a log) so the dashboard can show *checked vs. kept*.
5. **Store:** append the kept updates to the data store (JSON files in the repo, versioned by git).
6. **Write the report** (Gemini Flash, latest stable): generate the weekly report (§8) from that week's updates plus the history.
7. **Render and publish:** build the report web page + PDF, rebuild the dashboard, deploy to GitHub Pages.
8. **Log the run:** store run metadata (date, sources checked, items found / kept / dropped, errors, cost estimate).

### 7.3 Update record (schema)
```json
{
  "id": "revolut-2026-12-08-abc123",
  "company": "Revolut",
  "date": "2026-12-08",
  "type": "AI feature",              // Product launch | AI feature | Pricing change | UX change
  "title": "Revolut launches ...",
  "summary": "One or two sentences, factual.",
  "topics": ["ai_assistance", "financial_health"],  // 1–2 of the 8 topics in §7.4
  "pricing_direction": null,         // up | down | new | removed (pricing changes only)
  "ai_role": "supports_human",       // replaces_human | supports_human | customer_self_service (AI features only, else null)
  "markets": ["AT", "EU"],
  "source_url": "https://...",
  "source_type": "newsroom",         // newsroom | rss | app_store
  "confidence": "high"               // high | medium | low
}
```

### 7.4 Topic taxonomy
Every kept update gets **1–2 topics**. The topics mirror the publicly stated strategic priorities of a large CEE retail bank (Erste Group / George; see Appendix C). The names are neutral, so the product stays general. The order below is fixed and is used for filters and report deep dives.

| # | Topic (`id`) | Covers (examples) |
|---|---|---|
| 1 | Investing and wealth (`investing_wealth`) | Savings-plan pricing, ETF/stock universe, fractional shares, custody/order fees, interest on cash, robo/managed portfolios, kids'/retirement accounts, crypto products |
| 2 | AI and smart assistance (`ai_assistance`) | AI assistants/chat, AI spending insights, AI investment help, agentic features, AI partnerships |
| 3 | Platform and everyday banking (`platform_everyday`) | App redesigns, onboarding, new product lines in the app, super-app moves, user milestones |
| 4 | Financial health (`financial_health`) | Budgeting tools, savings goals, round-ups, education content, wellbeing scores, anti-gamification safeguards |
| 5 | Payments (`payments`) | Wero/EPI, instant payments, P2P, wallets, card alternatives, FX/cross-border fees, BNPL |
| 6 | Young customers (`young_customers`) | Teen/kids accounts, student offers, kids' investment accounts, social features |
| 7 | Trust and security (`trust_security`) | Fraud protection, outages, regulator actions, deposit-protection changes |
| 8 | Market moves (`market_moves`) | New licences, local IBANs, entry into Austria/CEE, new branches/entities |

Deliberately **not** topics: business/SME banking (the monitored set is mostly consumer-focused), sustainability (weak link to platform features), crypto as a separate topic (it's part of Investing and wealth).

**AI role** (AI features only): each AI feature records whether it *replaces* human service, *supports* human staff/advisers, or is *customer self-service*. This makes the "digital + human" trade-off visible.

### 7.5 Reliability requirements
- A failing source **must not** fail the whole run. Its error is logged and that company is marked "not checked this week".
- If the LLM returns invalid JSON, retry once, then skip the item and log it.
- The model must base its summaries **only on the fetched text** and never invent facts. Every report statement must trace back to a stored update with a source.
- A failed run leaves the previously published dashboard online.

## 8. Weekly report: "Fintech Radar – Weekly Report #N"

Published as a **web page** and a **downloadable PDF**, about 4–8 pages. Period: Monday to Sunday.

| # | Section | Content |
|---|---|---|
| 1 | **Executive summary** | The 5 most important developments of the week, each with company, one line and source |
| 2 | **Metrics overview** | Updates by company and by type; most active companies; this week vs. previous week; sources checked / items found / kept / filtered out |
| 3 | **AI tracker** | Every AI feature shipped this week, with its AI role (replaces / supports human / self-service); running tally of AI features by company |
| 4 | **Pricing and fee changes** | Table: company, what changed, direction (↑ / ↓ / new / removed), source |
| 5 | **Topic deep dives** | Short analysis for each topic (§7.4, in fixed order) with **≥ 2 updates** this week; the other topics are listed as "quiet this week" |
| 6 | **Trends** | Themes seen at several companies, with frequency counts |
| 7 | **What this means for incumbent banks** | Implications and possible responses for traditional banks' digital platforms |
| 8 | **Appendix** | Full list of updates with date, type, summary and source link |

Rules: neutral, factual tone; every claim linked to a source; sections with nothing to report say so explicitly and aren't filled with filler.

## 9. Dashboard

A single public page on GitHub Pages, rebuilt after every run. Exact layout and visual design will be defined in the **UI/UX Requirements Document**.

| # | Block | Content |
|---|---|---|
| 1 | **Header** | Updates this week, AI features tracked, pricing changes, last run date/time |
| 2 | **Filter bar** | Category (neobank / neo-broker / digital platform), market availability (🇦🇹 / EU / UK-only), home country, update type, topic, date range |
| 3 | **Charts** | Updates over time by type; AI features by company |
| 4 | **Update feed** | Filterable cards: company, type, date, summary, source link |
| 5 | **Company directory** | All 16 companies grouped by category; each card shows only the name and number of updates (click → filtered feed) |
| 6 | **Report archive** | All weekly reports: read on the web or download as PDF |

Requirements:
- Works on phone and laptop.
- **Filters are stored in the URL**, so a link can open a pre-filtered view (e.g. `?market=AT`). The default view shows all markets.
- No login, no company logos, no bank branding.
- A footer disclaimer (§11) and a link to the GitHub repo.
- A short "How it works" explanation (sources → agent → filter → report).

## 10. Technical architecture

| Concern | Choice | Reason |
|---|---|---|
| Code hosting | Public GitHub repo | Reviewers can inspect the code; free |
| Scheduler / runner | GitHub Actions (cron + manual trigger) | Free, no server to maintain |
| Dashboard hosting | GitHub Pages (public) | Free; content is all from public sources |
| Extraction LLM | Gemini 3.5 Flash-Lite (`gemini-3.5-flash-lite`), **free plan**; fallback `gemini-3.1-flash-lite` | Free; ~500 requests/day is far above a weekly run (~100–200). Model IDs confirmed live in the Mimmo project (Dec 2026) |
| Report LLM | Gemini Flash (latest stable), **free plan**; fallback Flash-Lite | 1 call per week fits the ~20/day free limit; better writing quality where it shows |
| Gemini project | Separate Google AI Studio project **"Fintech Radar" with no billing** | Can never be charged; own daily limits, so Mimmo's allowance isn't touched |
| Scraping | Firecrawl (free tier) → Jina Reader fallback | Handles JS and bot protection |
| App store | iTunes Lookup API | Free, no key |
| Storage | JSON files in the repo | Simple, versioned, no database |
| PDF | Generated from the report HTML during the run | One source for web and PDF |
| Secrets | GitHub Actions secrets: `GEMINI_API_KEY`, `FIRECRAWL_API_KEY` | Owner enters them; never committed |

Language and framework details are decided during the build (Claude Code), favoring the fewest moving parts.

## 11. Legal, branding and ethics
- **Independent personal project**, not affiliated with or endorsed by any company monitored or any bank. A disclaimer appears on the dashboard, in every report and in the README.
- **No logos or brand assets** of any company; names only.
- **Public sources only**; robots.txt and terms respected; low request volume.
- **Attribution:** every update links to its original source. No full articles are reproduced, only short summaries in our own words.
- The name "This Week in Fintech" is **not** used (existing brand).

## 12. Cost and accounts

| Item | Cost |
|---|---|
| GitHub (repo, Actions, Pages) | Free |
| Firecrawl | Free tier |
| Gemini API (Flash-Lite + Flash) | **€0**: free plan in a separate project with no billing |
| **Total** | **€0** |

- **Trade-off accepted:** on Gemini's free plan Google may use submitted content to improve its products. All inputs here are public news pages, so this is acceptable.
- **Free-plan limits** (reported, not published by Google): Flash-Lite ~500 requests/day, Flash ~20/day. A weekly run uses ~100–200 Flash-Lite calls and 1 Flash call; the backfill ~400 + 4, spread over two days if needed. Google sometimes answers "high demand" (503); handled by retries and a fallback model (TDD §8.4).
- Switching to the paid plan later is a configuration change (link billing to the project); estimated €3–6 for two months.
- Accounts: GitHub ✅ and Google AI Studio ✅ (both exist; used for Mimmo). The owner creates a **new AI Studio project "Fintech Radar" without billing** and its API key (≈ 2 min), and a **Firecrawl** account (free, no card). The owner pastes the keys into GitHub secrets themselves.

## 13. Definition of Done (v1)
1. **Weekly Reports #1–#4** (4-week backfill) are published as web + PDF and **reviewed by the owner** for factual errors.
2. **Dashboard** is live on GitHub Pages and works on phone and laptop; all filters work.
3. **One scheduled weekly run** has completed on its own via GitHub Actions.
4. **README** covers: problem and hypothesis, how it works, sources, monitored companies, cost, limitations (no help centers, no Google Play, weekly only), disclaimer.

Then the scope is frozen (§4.3).

## 14. Timeline (≈ 2 days, ≈ 10 owner-hours)
| When | What |
|---|---|
| Day 1 | Owner creates the Gemini project key and the Firecrawl account; build the pipeline, config and data store; test on 2–3 companies |
| Day 1–2 | Run the 4-week backfill for all 16; owner reviews Reports #1–#4; fix errors |
| Day 2 | Build the dashboard (after the UI/UX document); README; enable the weekly schedule; apply |
| After applying | First scheduled run on Monday; check that it succeeded (DoD #3) |

## 15. Risks and mitigations
| Risk | Mitigation |
|---|---|
| LLM states something false | Summaries only from fetched text; source link on every item; `confidence` field; owner reviews Reports #1–#4 before applying |
| A site changes or blocks scraping | Per-source error isolation; Firecrawl → Jina fallback; company marked "not checked" instead of the run failing |
| Too little news in a week | Sections say "no notable updates"; history and charts still give context |
| Free-plan limits reached or "high demand" errors | Retries + fallback model; finished items are skipped on re-run, so a stopped run resumes; one automatic retry of the weekly run a few hours later |
| Free plan shrinks or ends | Switch the project to the paid plan (config/billing change only, ≈ €3–6 for two months) |
| Model changes (Gemini) | Model names kept in config; switching needs no code change |
| Tight deadline | Scope freeze; dashboard design kept simple; weekly schedule only has to be proven after applying |

## 16. Open items
- **UI/UX Requirements Document:** visual design, layout details, chart styles (next step).
- Verify market availability and home-country tags (§5) during the build.

---

## Appendix A: competitor research behind the selection (12 Dec 2026)

Figures are mostly self-reported by the companies, and their "customer" definitions differ.

**Austria (only two companies publish Austrian figures)**
- **Trade Republic:** >250k Austrian customers (Apr 2026), up from 100k (Apr 2025). Austrian IBAN, automatic Austrian tax. [Der Standard](https://www.derstandard.at/story/3000000316708/trade-republic-fuehrt-kundensupport-ein)
- **Revolut:** >500k Austrian customers (Nov 2026), 2x in two years; Austrian IBAN planned for H1 2027. [broker-test.at](https://www.broker-test.at/news/revolut-knackt-500-000-kundinnen-und-kunden-in-oesterreich-oesterreichische-iban-kommt-2027-das-depot-bleibt-vorerst-litauisch/)
- Google Play finance ranking, Austria (Jan 2026): Revolut #1, Trade Republic #2. [AppBrain](https://www.appbrain.com/stats/appstore-rankings/top_free/finance/at)

**Europe, ordered by growth**
| Company | Latest figure | Growth | Source |
|---|---|---|---|
| Trade Republic | >10M customers, €150bn assets | 2x in 18 months | [Börsen-Zeitung](https://www.boersen-zeitung.de/banken-finanzen/trade-republic-ueberschreitet-marke-von-10-millionen-kunden) |
| Trading 212 | >5M funded accounts | +64% (2025) | [FinanceMagnates](https://www.financemagnates.com/forex/brokers/trading-212-group-revenue-climbs-70-to-3458-million-in-2025/) |
| Revolut | 68.3M retail customers (end-2025) | +30% | [Revolut](https://www.revolut.com/en-AT/news/revolut_reports_record_profit_of_2_3bn_for_2025_as_revenue_surges_to_6bn/) |
| Scalable Capital | >€60bn client assets; full bank licence 2026 | assets about +50% from Mar to Sep 2026 | [Factsheet](https://at.scalable.capital/assets/kcbf79ije7q7/4MLozomWin1KDsZ505S01v/f46f2c65a03b69571b95efc29b96983b/202609_Scalable_Capital_Factsheet_AT_en.pdf) |
| Bitpanda | 7.4M users (end-2025) | +25% | [The Block](https://www.theblock.co/news/business/2026-03-11-bitpanda-reports-430-million-adjusted-revenue-in-2025-as-user-base-grows-25-393233) |
| Monzo | 15.2M (Mar 2026) | about +25% | [FF News](https://ffnews.com/newsarticle/fintech/monzo-reports-strong-profitable-growth-1-7bn-revenue-and-172-6m-profit-as-it-adds-record-customers-in-the-uk-and-sets-its-sights-on-europe/) |
| Wise | 18.9M active (FY26) | +21% | [Wise FY26](https://www.investegate.co.uk/announcement/rns/wise-class-a--wise/wise-fy26-results/9637901) |
| N26 | 5.6M revenue-relevant customers (2025) | +16% | [N26](https://n26.com/en-at/press/press-release/n26-delivers-over-500m-euro-revenue-and-350m-euro-gross-profit-in-2025-hitting-first-full-year-of-net-profitability) |
| flatexDEGIRO | 3.72M accounts (Q3 2026) | +10% | [EconoTimes](https://econotimes.com/flatexDEGIRO-Q3-Profit-Rises-29-2-as-Gross-New-Accounts-Fall-25-7-1761246) |
| Klarna | 122M active consumers (Q3 2026) | +7% | [TNW](https://thenextweb.com/news/klarna-q3-2026-results-revenue-1bn-us-fair-financing) |
| bunq | 20–22M users (sources conflict) | signups +41% (company) | [Euromoney](https://www.euromoney.com/article/1rw11z02ex6sc4ww8044ko0kk/europes-best-digital-bank-2026-bunq/) |

**Other lenses considered:** direct threat to Austrian customers; AI leadership (Revolut AIR, bunq Finn, Klarna); Austrian-born players (Bitpanda); app ratings; segment threats (investing, FX/travel, BNPL, youth). Incumbent banks' apps (George, Raiffeisen Mein ELBA, ING, bank99) were considered and **excluded** to keep the product general and focused on neobanks, neo-brokers and digital platforms.

## Appendix C: Erste Group / George strategic priorities (research, 13 Dec 2026)

Basis for the topic taxonomy (§7.4). Evidence is from public sources; inferred points are marked.

| Rank | Priority | Evidence | Strength |
|---|---|---|---|
| 1 | Investing and wealth | CEO Bosek names asset-management expansion a core lever of the 2030 plan ([Q2 2026 call](https://www.investing.com/news/transcripts/earnings-call-transcript-erste-group-posts-record-q2-2026-profit-lifts-outlook-93CH-4822723)); George Selfinvest-Depot launched May 2026 against Trade Republic, N26, flatex ([Leadersnet](https://www.leadersnet.at/news/99932,erste-bank-sagt-trade-republic-n26-co-den-kampf-an.html)) | Strong |
| 2 | AI-supported advice ("Hey George") | "We are enhancing George with AI-supported digital advice"; live in CZ and RO ([Euromoney](https://www.euromoney.com/article/78slla2659gkkc4k0gkscoksg/cees-best-bank-2026-erste-group/)); Austrian launch not yet confirmed | Strong |
| 3 | George as the single digital platform | "Our digital platform George is of utmost importance" ([Annual report 2025](https://www.erstegroup.com/en/investors/annualreport2025/strategy)) | Strong |
| 4 | Financial health | Purpose "to foster prosperity and financial health" ([CEO letter](https://www.erstegroup.com/en/investors/annualreport2025/letter_ceo)) | Strong |
| 5 | Payments / European payment sovereignty | Erste Bank joined EPI (Wero) in June 2026 ([ORF](https://orf.at/stories/3434064/)) | Medium |
| 6 | Young customers | Bitpanda CEO hired for group asset management; George Junior coming to Austria ([trend](https://www.trend.at/unternehmen/bitpanda-ceo-wechselt-zur-erste-group)) | Medium |
| 7 | Trust and security | Hey George fraud use cases; caution on AI errors ([trend](https://www.trend.at/ceo-dinner/trend-ceo-breakfast-in-alpbach-mit-gerda-burgstaller-holzinger)) | Medium |
| 8 | Regional expansion (CEE) | Santander Bank Polska integration, 18–24 months | Strong for group, low for George |

**De-prioritised:** "shiny" tech for its own sake and the digital euro ([xyz.pl interview](https://xyz.pl/poland-unpacked/erstes-ceo-on-poland-blik-and-why-banks-must-stop-chasing-shiny-tech-2062/)). Human advice stays part of the model (Holzinger-Burgstaller), so the AI-role field (§7.4) reflects a hybrid stance (*inferred*).

## Appendix B: decision log (from the requirements interview)
| Decision | Outcome |
|---|---|
| Audience | Built like an internal PM tool; judged by a recruiter in about 5 minutes |
| George baseline | Dropped; product kept general (reusable for other applications) |
| Name | "Fintech Radar" ("This Week in Fintech" is an existing brand) |
| Companies | 16 across neobanks, neo-brokers, digital platforms; filterable |
| Sources | Newsroom/blog (RSS or Firecrawl), App Store notes; no web search, no help centers / Google Play |
| Noise filter | Customer-facing changes only; checked vs. kept shown |
| Output | Detailed weekly report (web + PDF) + dashboard |
| Backfill | Last 4 weeks → Reports #1–#4 at launch |
| Schedule | Mondays 06:00 Vienna |
| Hosting | GitHub Pages, public |
| LLM | Gemini 3.5 Flash-Lite (extraction) + Gemini Flash (report), **free plan**, separate no-billing project → €0 (revised 14 Dec after reviewing the Mimmo setup) |
| "Hours saved" metric | Dropped |
| Visual design | Defined in UI-UX-REQUIREMENTS.md |
| Topics | 8 neutral topics mirroring Erste's stated priorities (§7.4, Appendix C); max 2 per update |
| Deep dives | Fixed topic order; only topics with ≥ 2 updates |
| AI role field | Replaces / supports human / self-service, shown in AI tracker |
| Default market filter | All markets; filters shareable via URL (Erste link opens `?market=AT`) |
| Scope after v1 | Frozen; fixes only |
