# Fintech Radar: UI/UX Requirements

| | |
|---|---|
| **Status** | Approved for build (v1) |
| **Date** | 13 December 2026 |
| **Related** | [PRD.md](PRD.md) (scope, data, pipeline) |
| **Platform** | Static website on GitHub Pages; phone and laptop |

This document defines **how Fintech Radar looks and behaves**. *What* it does is defined in the PRD. If the two conflict, the PRD decides the scope and this document decides the presentation.

---

## 1. Design principles

1. **Clear in 5 seconds.** A recruiter must understand what this is, see that it's real and automated, and know where to click before scrolling.
2. **Tool + publication.** Dashboard pages are a clean, light, Swiss-style analytics tool. Report pages read like a polished research publication.
3. **Evidence everywhere.** Every update and every report claim shows its date and a source link. No unsourced statements.
4. **Restraint.** One accent color, few components, no decoration. Few features, each one robust.
5. **Accessible by default.** WCAG 2.2 AA: contrast, keyboard use, screen readers, reduced motion. Color is never the only signal.

**Explicitly not:** marketing hero banners, dark mode, logos of any company, bank brand colors, scroll-triggered animation, chat, login.

## 2. Information architecture

```
Fintech Radar
├── Overview        (default; dashboard)
├── Reports         (archive list)
│   └── Report #N   (reading view + PDF)
├── Companies       (directory of 16)
└── About           (how it works, sources, limits, disclaimer)
```

- **Top bar** (all pages): wordmark "Fintech Radar" (left) · tabs *Overview · Reports · Companies* · *About* link (right).
- Active tab: accent color text + 2px accent underline.
- **Deep links:** every page and every report has its own URL. Filters are kept in the URL query (PRD §9), e.g. `/?market=AT&topic=investing_wealth`. Back/forward restores the previous filter state.
- **Footer** (all pages): disclaimer line · "Source code on GitHub" link · "Data from public sources, updated weekly".

## 3. Pages

### 3.1 Overview (default page)
Validated by the mockup reviewed on 13 Dec 2026. Top to bottom:

| # | Block | Requirements |
|---|---|---|
| 1 | **Intro** | One sentence: *"An AI agent that checks 16 neobanks, neo-brokers and fintech platforms every week and reports what changed."* · Primary button **"Read the latest report →"** · Run status line: *"Last run Mon 14 Dec, 06:02 · next run Mon 21 Dec"* (clock icon, muted). If the last run failed: amber notice *"Last run incomplete. Showing data from [date]."* |
| 2 | **Headline numbers** | 4 tiles: *Updates this week* (with ± vs last week) · *AI features tracked* (since first run) · *Pricing changes* (this week) · *Items checked* (with "N filtered out"). Desktop: 4 in a row; phone: 2×2. |
| 3 | **Filter bar** | Dropdown chips: **Category** (Neobank / Neo-broker / Digital platform) · **Market** (Austria / EU / UK-only) · **Type** (4 types) · **Topic** (8 topics, PRD §7.4) · **Company** · **Period** (This week / Last 4 weeks / All). Multi-select within a filter. Active filters shown as accent chips with ✕. Filters apply to the numbers, charts and feed together. |
| 4 | **Charts** | Two cards side by side (stacked on phone): **Updates per week by type** (stacked bars, ≥ 4 weeks) and **AI features by company** (horizontal bars, sorted descending). Specs in §6. |
| 5 | **Update feed** | Header: "Update feed" + result line *"34 updates · 2 filters active · Clear filters"*. Cards (§5.3), newest first. Shows 20, then **"Show more"** (+20). |

**Empty filter result:** *"No updates match these filters."* + "Clear filters" button. Never a blank area.

### 3.2 Reports (archive)
- List of reports, newest first. Each row: **"Weekly Report #N"** · period (e.g. *7–13 Dec 2026*) · 1-line headline (first executive-summary point) · update count · actions **Read** and **PDF ↓**.
- Latest report marked with a "Latest" badge.

### 3.3 Report reading view (Report #N)
- **Header:** "Fintech Radar – Weekly Report #N" · period · published date · **Download PDF** button · "‹ Previous / Next ›" report links.
- **Layout (desktop ≥ 1024px):** sticky **table of contents** on the left (8 sections, PRD §8; current section highlighted on scroll); reading column on the right, **max 68 characters wide**.
- **Layout (phone/tablet):** collapsible **"Contents"** menu at the top; single column.
- **Body text** in serif (§4.2). Headings, tables, numbers and labels in sans.
- **Metrics section:** key figures as large numbers (tile style, as on Overview), then compact tables.
- **AI tracker:** table with company · feature · date · **AI role** badge (*Replaces human* / *Supports human* / *Self-service*) · source.
- **Pricing table:** direction shown as icon **and** word (↑ Increase / ↓ Decrease / New / Removed).
- **Topic deep dives:** in fixed topic order; quiet topics listed in one line: *"Quiet this week: Young customers, Market moves."*
- **Sources:** inline "↗" link directly after each claim, opening in a new tab. Appendix as a table.
- Footer of the report: disclaimer + "Generated automatically on [date] by Fintech Radar".

### 3.4 Companies
- Grid of 16 company cards (4 per row on desktop, 1 on phone), grouped by category with a heading per group.
- Each card shows **only the company name and its number of updates** (last 4 weeks), e.g. "Revolut · 3 updates". Simplified on 14 Dec 2026 after the mockup review.
- Clicking a card opens **Overview filtered to that company** (`/?company=revolut`).
- No logos: company names only.

### 3.5 About
Short page, plain text and one simple diagram:
1. **The problem**: manual competitor monitoring (2–3 sentences).
2. **How it works**: diagram *Sources → Collect → Filter (customer-facing changes only) → Analyse → Report*, with one line per step.
3. **What counts as an update**: kept vs. dropped rules (PRD §7.2 step 4).
4. **Topics**: the 8 topics with one-line definitions.
5. **Sources and limits**: newsrooms, RSS, App Store notes; no help centers, no Google Play, weekly only; AI can make mistakes, so every item links to its source.
6. **Cost and tech**: GitHub Actions, Gemini, Firecrawl; ≈ €3–6 total.
7. **Disclaimer** and link to the repo.

## 4. Visual system

### 4.1 Colors (light mode only)

| Token | Hex | Use |
|---|---|---|
| `--bg` | `#FAFAF9` | Page background (off-white) |
| `--surface` | `#FFFFFF` | Cards, top bar, tiles |
| `--surface-muted` | `#F4F4F5` | Headline number tiles, table header |
| `--text` | `#111827` | Primary text |
| `--text-secondary` | `#4B5563` | Supporting text |
| `--text-muted` | `#6B7280` | Metadata, captions (min 4.5:1 on white) |
| `--border` | `#E5E7EB` | 1px hairlines |
| `--accent` | `#0F766E` | Deep teal: links, primary button, active tab, active filters |
| `--accent-hover` | `#115E59` | Hover/pressed |
| `--accent-tint` | `#F0FDFA` | Active filter chip background |
| `--warning` | `#B45309` | "Not checked", incomplete run |
| `--danger` | `#B91C1C` | Errors only |

**Update-type colors.** Always shown together with an icon and a text label:

| Type | Text / chart | Badge background | Icon (Lucide) |
|---|---|---|---|
| Product launch | `#1D4ED8` | `#EFF6FF` | `rocket` |
| AI feature | `#6D28D9` | `#F5F3FF` | `sparkles` |
| Pricing change | `#B45309` | `#FFFBEB` | `receipt-euro` (or `tag`) |
| UX change | `#15803D` | `#F0FDF4` | `layout-dashboard` |

- **Topics are not color-coded.** They use neutral grey chips (`--surface-muted` + `--text-secondary`), to keep color reserved for the 4 types.
- No George/Erste colors, no gradients, no shadows except a subtle card hover (`0 1px 3px rgba(0,0,0,.06)`).
- All text/background pairs must meet **4.5:1** (normal text) or **3:1** (large text, chart marks, UI boundaries). Verify during the build.

### 4.2 Typography

| Role | Font | Size / line height | Weight |
|---|---|---|---|
| Page title (H1) | Inter | 30 / 1.2 | 600 |
| Section (H2) | Inter | 24 / 1.25 | 600 |
| Subsection (H3) | Inter | 20 / 1.3 | 600 |
| UI body | Inter | 16 / 1.5 | 400 |
| Small / meta | Inter | 14 / 1.45 | 400 |
| Caption / badge | Inter | 12 / 1.4 | 500 |
| Big number | Inter, `tabular-nums` | 32 / 1.1 | 600 |
| **Report body** | **Source Serif 4** | 18 / 1.65 | 400 |

- Both from Google Fonts, `display=swap`, system-font fallback.
- All numbers in tables and tiles use `font-variant-numeric: tabular-nums`.
- Minimum text size 12px; body never below 16px on phone.
- Sentence case for all headings, buttons and labels.

### 4.3 Spacing, grid, shape
- 4px base scale: 4 · 8 · 12 · 16 · 24 · 32 · 48 · 64.
- Max content width **1200px**, centered; side padding 16px (phone) / 32px (desktop).
- Report reading column max **68ch**.
- Radius: **8px** cards and tiles, **6px** buttons, chips and inputs.
- Borders: 1px `--border`.

### 4.4 Icons
- **Lucide** (SVG, outline, 1.75px stroke), 16–20px. No emoji as icons. (Market flags in the market badge are the one exception, always paired with text.)
- Decorative icons `aria-hidden="true"`; icon-only buttons get an `aria-label`.

## 5. Components

### 5.1 Badges
- **Type badge:** icon + label on type tint (§4.1), 12px, radius 6px.
- **Market badge:** "🇦🇹 Austria" / "EU" / "UK-only", neutral outline.
- **AI role badge:** *Replaces human* / *Supports human* / *Self-service*, neutral outline with icon (`user-x` / `users` / `user`).
- **Topic chip:** neutral grey, max 2 per card.
- **Status:** "Latest" (accent tint), "Some sources not checked" (warning text + icon, in the run status line).

### 5.2 Buttons and links
- **Primary** (max one per view): accent fill, white text, 40px tall (44px on touch).
- **Secondary:** white, 1px border, text color.
- **Links:** accent color, underline on hover/focus. External links end with "↗" and open in a new tab with `rel="noopener"`.

### 5.3 Update card (feed)
```
[Company name]  [Type badge]                            [10 Dec 2026]
Headline in one line (16px, 500)
Two-line summary (14px, secondary text)…
[Topic chip] [Topic chip]  [Market badge]                     Source ↗
```
- Whole card is not clickable (only "Source ↗"), to avoid accidental navigation.
- Summary clamps at 2 lines with "More" to expand in place.
- Low-confidence items (PRD `confidence: low`) show a small *"Low confidence"* note.

### 5.4 Headline number tile
Label (13px secondary) → number (32px tabular) → context line (12px; green for an increase, never red for a decrease, since more or fewer updates isn't good or bad).

### 5.5 Filter controls
- Desktop: chip row; each chip opens a dropdown with checkboxes, a search field for Company, and "Apply" happening instantly on change.
- Phone: one **"Filters (n)"** button opening a **bottom sheet** with all filters stacked, a **"Show N updates"** button and a **"Clear all"** button.
- Changing filters updates the URL without reloading the page.

### 5.6 States
| State | Requirement |
|---|---|
| Loading | Skeleton blocks in the shape of tiles, charts and cards (no spinners for content) |
| Empty (filters) | Message + "Clear filters" |
| Empty (quiet week) | "No customer-facing updates this week. 187 items checked, all filtered out." |
| Source failed | Run status line on Overview: "Last run incomplete: N companies not checked" (amber), listing them on hover/tap |
| Data failed to load | "Couldn't load the latest data. Refresh the page to try again." |

## 6. Charts
- Library: **Chart.js**, SVG/canvas with fixed height (240px desktop, 220px phone) so the page never jumps.
- **Updates per week by type:** stacked vertical bars; x = ISO week ("W50 · 7–13 Dec"); colors = type colors in a fixed order; legend above with icons + labels; hover/focus tooltip with the count per type and total.
- **AI features by company:** horizontal bars, single violet, sorted descending, value label at bar end; companies with 0 hidden.
- Both: title, axis labels, **"View as table"** toggle (an accessible data table), no pie or donut charts, no 3D, gridlines light grey.
- Charts follow the active filters.

## 7. Responsive behavior

| Breakpoint | Layout |
|---|---|
| **< 640px** (phone, design starts here) | Single column; tabs collapse into a menu button; tiles 2×2; charts stacked; filters in a bottom sheet; report contents collapsible |
| **640–1023px** (tablet) | Tiles in a row of 4 if they fit, else 2×2; charts stacked; filter chips wrap |
| **≥ 1024px** (laptop) | Charts side by side; report sticky table of contents |
| **≥ 1440px** | Content stays at 1200px max, centered |

- Test widths: **375, 768, 1024, 1440px**.
- No horizontal page scroll at any width; wide tables scroll inside their own container.
- Touch targets ≥ **44×44px** with ≥ 8px spacing.
- Viewport meta set; pinch zoom never disabled.

## 8. Accessibility (WCAG 2.2 AA)
- Contrast as in §4.1; verified with a checker.
- Full keyboard use: logical tab order, visible **focus ring** (2px accent outline + 2px offset), Escape closes dropdowns and the bottom sheet, focus returns to the trigger.
- Semantic HTML: landmarks (`header`, `nav`, `main`, `footer`), one H1 per page, ordered headings.
- Filters announce result changes via a polite live region ("34 updates").
- Charts have a text summary and the table alternative.
- Color never the only signal (icons + labels on types, words on pricing direction).
- `prefers-reduced-motion`: all transitions off.
- `lang="en"`; links say where they go ("Read Weekly Report #4", not "click here").

## 9. Motion
- Hover and state changes: 150–200ms ease-out. Bottom sheet and dropdowns: 200–250ms in, faster out.
- Animate only opacity and transform.
- No scroll-triggered animation, no page-load animations beyond the skeleton → content fade.

## 10. PDF report
- Format **A4 portrait**, generated from the report HTML (one source).
- **Cover:** "Fintech Radar", "Weekly Report #N", period, published date, independent-project note.
- **Pages:** header with report title, footer with page number "N / total" and the disclaimer.
- Body serif 11pt, headings sans; tables never split mid-row; sections start where they fit, with no orphaned headings.
- Links stay clickable; URLs are printed in the appendix.
- Charts rendered as static images; colors print-safe and still readable in greyscale (labels carry the meaning).
- Target 4–8 pages, file under 2 MB.

## 11. Copy and tone
- Sentence case; short, factual, neutral. No hype words ("revolutionary", "game-changing").
- Dates as "10 Dec 2026"; weeks as "W50 · 7–13 Dec".
- Companies are named as written by themselves (e.g. "bunq", "flatexDEGIRO").
- Disclaimer (verbatim, everywhere it appears): *"Fintech Radar is an independent personal project. It isn't affiliated with or endorsed by any company it monitors. All information comes from public sources; summaries are AI-generated and may contain errors. Always check the linked source."*

## 12. Performance
- Static files only; data as pre-built JSON.
- First view usable in **under 2 seconds** on a mid-range phone over 4G.
- Fonts preloaded with `display=swap`; Chart.js loaded after the first content.
- Reserve space for charts and tiles so the layout doesn't shift (CLS < 0.1).

## 13. Acceptance checklist (part of PRD Definition of Done #2)
- [ ] Overview, Reports, Report view, Companies and About built as specified.
- [ ] All filters work together, are reflected in the URL, and survive reload and back/forward.
- [ ] `/?market=AT` opens the Austria view.
- [ ] Tested at 375, 768, 1024 and 1440px: no horizontal scroll, touch targets ≥ 44px.
- [ ] Keyboard-only walkthrough of every page passes; focus always visible.
- [ ] Contrast checked for every color pair in §4.1.
- [ ] Charts have the table alternative and work with filters.
- [ ] Empty, loading and failure states visible and worded as in §5.6.
- [ ] PDF downloads for every report and matches §10.
- [ ] Disclaimer on every page, report and PDF; no logos or bank colors anywhere.
- [ ] `prefers-reduced-motion` respected.
