# Fintech Radar: Progress Log

Updated at the end of every milestone (see [IMPLEMENTATION-PLAN.md](IMPLEMENTATION-PLAN.md)). Newest entry on top. Each entry: what was built, deviations from the docs, gotchas, owner decisions.

---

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
- **Owner setup status:** GitHub ✅ · Google AI Studio ✅ (account exists; new project + key still to create before M3) · Firecrawl ⬜ (during M2).
- **Next:** Milestone 1 (project skeleton). Not started: owner asked to wait.
