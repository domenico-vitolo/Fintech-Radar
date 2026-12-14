# Fintech Radar: Implementation Plan

| | |
|---|---|
| **Date** | 14 December 2026 |
| **Related** | [PRD.md](PRD.md) · [UI-UX-REQUIREMENTS.md](UI-UX-REQUIREMENTS.md) · [TDD.md](TDD.md) |
| **Total estimate** | ≈ 10–12 hours of build time over 1–2 days, plus ≈ 1.5 hours of your time |
| **Running cost** | €0 (Gemini free plan in a separate no-billing project; Firecrawl free; GitHub free) |
| **Progress log** | [PROGRESS.md](PROGRESS.md), updated at the end of every milestone |

The build is split into **8 small milestones**. Each one ends with something **you can see and check yourself**, and a test that must pass before moving on. No milestone starts until the previous one is checked.

**Legend:** 🧑 = action needed from you · ✅ = how you check it · 🧪 = automated test that must pass

## How each milestone is built (same method as Mimmo)

1. **One fresh session per milestone.** You start a new Claude Code session in this folder and type: *"Do milestone M<n> from IMPLEMENTATION-PLAN.md."* A fresh session starts with an empty history, so it's faster and cheaper, and it reads everything it needs from the documents and PROGRESS.md.
2. **Executor + advisor.** The session's model does the work. A stronger model (Opus, as a subagent) is consulted only twice per milestone: a short plan at the start, after reading the PRD, TDD and UI-UX docs, and a review of the finished changes against the TDD at the end. It also helps if the work gets stuck.
3. **Read-only scout.** Quick lookups (finding files, reading logs, checking a docs page) go to a small, cheap model.
4. **Close-out.** The session runs the milestone's tests, shows you the ✅ check, writes what was built, any deviations from the docs and any gotchas into **PROGRESS.md**, and commits.
5. **Gemini in tests.** All automated tests use a **fake Gemini**; the real one is used only in the live checks (≤ ~30 calls each), so the free daily allowance stays available for the real runs.

---

## Milestone 1: Project skeleton (≈ 45 min)
- **Tasks:** create the folder structure (TDD §4), settings files, data formats (TDD §6), week/date helpers, test setup, GitHub CI workflow.
- 🧪 `pytest` passes (week math in Vienna time, data format checks).
- ✅ You open the project folder and see the structure from TDD §4; I show you the green test result.
- 🧑 None.

## Milestone 2: Sources for all 16 companies (≈ 1.5 h)
- **Tasks:** find and verify each company's newsroom URL, RSS feed and App Store ID; write `companies.yaml`; build the RSS, page-reader and App Store collectors. **Free sources only** (RSS, App Store, Jina Reader), no keys needed yet.
- 🧪 Collector tests on saved sample pages pass.
- ✅ I give you a table: for each of the 16 companies, how many articles from last week were found and from which source. Any company with 0 is flagged.
- 🧑 **Create the Firecrawl account** (free, no card) and send me a message when done. I'll show you where to paste the key (Milestone 6); you never paste it in the chat.

## Milestone 3: AI extraction on 3 companies (≈ 1.5 h)
- **Tasks:** Gemini connection on the free plan (retries, fallback model, call cap, usage log; TDD §8.4, same pattern as Mimmo); extraction prompt; noise filter; quote check (TDD §8.1); storage.
- 🧪 Tests with a fake AI pass; offline pipeline run on sample data passes.
- 🧑 **Before this milestone: in Google AI Studio (which you already use for Mimmo), create a new project "Fintech Radar" with no billing and copy its API key** (≈ 2 min, guided). Don't reuse Mimmo's key: limits are per project. For local testing you paste the key into a local `.env` file that is never uploaded.
- The session also confirms the Flash model ID on the live model list and notes AI Studio's current free-plan limits in PROGRESS.md.
- ✅ **Live test** on Revolut, Wise and Trade Republic for last week. You get a list: each kept update with its summary, type, topics and source link, plus the dropped items with their reason. **You open 3–4 source links and check the summaries are correct.** Number of Gemini calls shown (expected ≤ ~30, cost €0).

> **Go/no-go checkpoint:** if the summaries or labels are wrong, we fix the prompt here, before spending on all 16 companies.

## Milestone 4: Weekly report (≈ 1.5 h)
- **Tasks:** metrics computed in code; report prompt; validator (only real update IDs, trend rules, quiet topics); fallback "numbers-only" report.
- 🧪 Validator tests pass (fake references removed, quiet topics correct).
- ✅ Full live run on all 16 companies for last week. You read the generated report text and check that every claim has a working source link and the numbers match the update list.

## Milestone 5: Report web page, PDF and website (≈ 2 h)
- **Tasks:** report page and PDF (TDD §10); convert the approved mockup into the real site using real data; filters in the link.
- 🧪 Site build test passes; no browser errors.
- ✅ You open the site locally in the browser pane: Overview, Reports, report page, PDF download, Companies, About, all with real data. You try `?market=AT` and a few filters, and look at it in the phone view.

## Milestone 6: Automation and going online (≈ 1 h)
- **Tasks:** weekly workflow (TDD §11), data commit, deploy to GitHub Pages, run summary.
- 🧑 **Create the GitHub repository** (I tell you the exact name/settings), **add the two keys as GitHub secrets**, and **turn on GitHub Pages** (source: GitHub Actions). About 15 minutes, guided.
- ✅ I start a manual run; you watch it turn green in GitHub and open the **public link**. The dashboard shows last week's data online.

## Milestone 7: 4-week backfill and your review (≈ 1 h build + ≈ 45 min your review)
- **Tasks:** run the backfill → Weekly Reports #1–#4; fix whatever the review finds.
- ✅ **You review all 4 reports** with a short checklist: (1) open every executive-summary link and check the claim; (2) check each trend names at least 2 companies; (3) nothing reads as invented or exaggerated; (4) PDF looks right. I fix anything you flag and re-run that week.
- 🧪 Every report passes the validator; Gemini calls for the backfill shown (≈ 400 Flash-Lite + 4 Flash, cost €0). If the free daily limit is hit, the backfill stops cleanly and **finishes on a second run the next day**, so plan this milestone across two days if needed.

## Milestone 8: README and launch (≈ 45 min)
- **Tasks:** README (problem, how it works, sources, companies, cost, limits, disclaimer, screenshots); turn on the Monday schedule; final checks from UI-UX §13.
- ✅ You read the README on GitHub and the final site on your phone and laptop.
- 🧑 **Apply / send the link.** After the first automatic Monday run, check it ran (green in GitHub, new report on the site) → PRD Definition of Done met, **scope frozen**.

---

## Minimum showable version (if time runs short)

Stop after these and still have something solid to send:

| Cut | What you'd have |
|---|---|
| **Must have** | Milestones 1–6 + backfill of **2 weeks** (Reports #1–#2), reviewed, online at a public link, short README |
| **Can follow after applying** | Reports #3–#4, README screenshots, the automatic Monday schedule (mention "it runs weekly from Monday" in your message) |
| **Never cut** | Your review of the published reports, the disclaimer, source links on every item |

## Your actions at a glance

| When | Action | Time |
|---|---|---|
| During Milestone 2 | Create Firecrawl account (free) | 5 min |
| Before Milestone 3 | In Google AI Studio: new project "Fintech Radar" (no billing) + API key | 2 min |
| Milestone 3 | Check 3–4 summaries against their sources | 10 min |
| Milestone 4 | Read the first full report | 10 min |
| Milestone 6 | Create GitHub repo, add 2 secrets, enable Pages | 15 min |
| Milestone 7 | Review Reports #1–#4 with the checklist | 45 min |
| After launch | Confirm the first Monday run succeeded | 2 min |
