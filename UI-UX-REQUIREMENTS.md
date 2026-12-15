# Fintech Radar: UI/UX Requirements

| | |
|---|---|
| **Status** | Approved for build (v1); Overview redesign applied 15 Dec 2026 (see §14) |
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

- **Top bar** (all pages): wordmark "Fintech Radar" (left) · tabs *Overview · Reports · Companies · About* · "Source code ↗" link (right; in the phone menu below 640px).
- Active tab: accent color text + 2px accent underline.
- **Deep links:** every page and every report has its own URL. Filters are kept in the URL query (PRD §9), e.g. `/?market=AT&topic=investing_wealth`. Back/forward restores the previous filter state.
- **Footer** (all pages): disclaimer line · "Source code on GitHub" link · "Data from public sources, updated weekly".

## 3. Pages

### 3.1 Overview (default page)
Redesigned on 15 Dec 2026 after a design review (mockup: `mockup/overview-v2.html`). Top to bottom:

| # | Block | Requirements |
|---|---|---|
| 1 | **Lead** (static, all companies, latest week) | Eyebrow *"Latest week · W50 · 7–13 Dec 2026"* · visible **H1 with this week's answer**: *"4 customer-facing changes this week, from 3 of the 16 fintechs we watch"* (quiet week: *"No customer-facing changes this week…"*) · one line on what the agent does · primary **"Read Weekly Report #N →"** + secondary **"Download PDF"** (when the PDF exists) · **stat row** (hairlines on the page background, no grey tiles): *Updates this week* (± vs previous week) · *AI features* (this week; "N since W47") · *Pricing changes* · *Companies active* (N / 16). Desktop: 4 in a row; phone: 2×2. |
| 2 | **"What the agent read this week"** panel (beside the lead on desktop, below on phone) | Items checked → dropped as noise (with the count per drop reason) → kept, plus a unit strip (one square per item, kept ones in accent). Ends with the run status line: *"All 16 companies checked · Last run Mon 14 Dec, 23:25 · next run Mon 21 Dec"*; incomplete runs show the amber notices of §5.6 here. Phone: reasons hidden (still read to screen readers). |
| 3 | **Filter bar** (sticky under the top bar) | **"Filters (n)"** button (opens the filter sheet, §5.5) · **Period** segmented control (*This week / 4 weeks / All*, default All) · the 4 **type** toggles (icon + label) · **"Available in Austria"** toggle. Desktop/tablet: wraps; phone: one row that scrolls sideways. |
| 4 | **Update feed** (main column) | Header "Update feed" + result line *"14 updates · 1 filter active · Clear filters"* + removable **active-filter chips** (accent, ✕). Cards (§5.3) **grouped by week**, each week headed *"W50 7–13 Dec · 4 updates"* with a link to that week's report. Shows 20, then **"Show N more"**. |
| 5 | **Side column** (right on desktop ≥ 1024px; after the feed below) | **Updates per week by type** and **Activity by company** (§6). |

- The lead and the panel always describe the whole latest week (they are the headline). Filters apply to the feed and both charts.
- **Empty filter result:** *"No updates match these filters."* + "Clear filters" button. Never a blank area.

### 3.2 Reports (archive)
- List of reports, newest first. Each row: **"Weekly Report #N"** · period (e.g. *7–13 Dec 2026*) · 1-line headline (first executive-summary point) · update count · actions **Read** and **PDF ↓**.
- Latest report marked with a "Latest" badge.

### 3.3 Report reading view (Report #N)
- **Header:** "Fintech Radar – Weekly Report #N" · period · published date · **Download PDF** button · "‹ Previous / Next ›" report links.
- **Layout (desktop ≥ 1024px):** sticky **table of contents** on the left (7 sections, PRD §8; current section highlighted on scroll); reading column on the right, **max 68 characters wide**.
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
| `--surface-muted` | `#F4F4F5` | Table header, topic chips, empty grid cells |
| `--text` | `#111827` | Primary text |
| `--text-secondary` | `#4B5563` | Supporting text |
| `--text-muted` | `#5F6672` | Metadata, captions (≥ 4.5:1 on white and on `--surface-muted`; `#6B7280` was 4.4:1 on grey) |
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
| AI feature | `#BE185D` | `#FDF2F8` | `sparkles` |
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
- Radius: **6px** panels, tiles and buttons, **4px** badges and topic chips; filter chips and the period control are pill-shaped.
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
10 Dec   [Company name]  [Type badge] [AI role / pricing direction]
         Headline (17px, 600, sentence case)
         Full summary (15px, secondary text, max 68ch)
         [Topic chip] [Topic chip]  [Market badge]  [Low confidence]        Source ↗
```
- Rows separated by hairlines (no boxed cards). The date sits in a left column on desktop and inline after the company name on phone.
- Whole card is not clickable (only "Source ↗", whose accessible name names the company and headline and says it opens a new tab).
- **No 2-line clamp:** summaries are one or two sentences and the key fact is often at the end.
- Market badge in words: *Available in Austria* / *EU* / *UK only* (no flag emoji: Windows shows it as "AT").
- Low-confidence items show a small *"Low confidence"* note.

### 5.4 Stat row
Label (13px secondary) → number (30px tabular; 26px on phone) → context line (13px muted; green for an increase, never red for a decrease). Separated by 1px hairlines, on the page background.

### 5.5 Filter controls
- **Filter bar** (§3.1 #3): Period, types and the Austria toggle are one click away; toggles use `aria-pressed`.
- **"Filters (n)"** opens a **filter sheet** (native `<dialog>`, so focus is trapped and Escape closes it; focus returns to the button): a **centred window** on desktop and tablet (up to 760px wide, options as toggle chips in the same style as the filter bar, with a tick when selected), a **bottom sheet** on phone. Groups: Type, Category, Market, Topic, Company (with a search field). Each change applies at once; footer **"Clear all"** and **"Show N updates"** (closes the sheet). Clicking the backdrop closes it.
- Active filters (other than period) appear as removable chips above the feed.
- Changing filters updates the URL without reloading the page; back/forward restores them.

### 5.6 States
| State | Requirement |
|---|---|
| Loading | Skeleton blocks in the shape of the filter bar, cards and charts (no spinners for content) |
| Empty (filters) | Message + "Clear filters" |
| Empty (quiet week) | "No customer-facing updates this week. 187 items checked, all filtered out." |
| Source failed | Run status line on Overview: "Last run incomplete: N companies not checked" (amber), listing them on hover/tap |
| Data failed to load | "Couldn't load the latest data. Refresh the page to try again." |

## 6. Charts
- Plain **HTML/CSS** (no chart library since 15 Dec 2026): fixed height so the page never jumps, readable without JavaScript-drawn canvas, and every value is text.
- **Updates per week by type:** stacked vertical bars for up to 8 weeks; colors = type colors in a fixed order; total above each bar; x labels "W50 / 7–13 Dec"; legend above; one-line text summary; **"View as table"** toggle (an accessible data table).
- **Activity by company:** a grid of every company in scope × the last 4 tracked weeks, grouped by category; cell = number of updates (teal steps for 1 / 2 / 3+, grey "·" for none, read as "0 updates"). It replaces "AI features by company", which showed a single bar most weeks; the grey cells also show that every company was checked. Selecting a company name filters the Overview to it.
- No pie or donut charts, no 3D. Both follow the active filters (the grid ignores the period, it always shows 4 weeks).

## 7. Responsive behavior

| Breakpoint | Layout |
|---|---|
| **< 640px** (phone, design starts here) | Single column; tabs collapse into a menu button; stat row 2×2; filter bar scrolls sideways; filter sheet from the bottom; feed before the charts; report contents collapsible |
| **640–1023px** (tablet) | Lead and panel stacked; filter bar wraps; charts side by side below the feed (stacked below 768px) |
| **≥ 1024px** (laptop) | Lead beside the panel; feed beside the chart column; report sticky table of contents |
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
- Fonts preloaded with `display=swap`; no chart library.
- Reserve space for the filter bar, feed and charts so the layout doesn't shift (CLS < 0.1).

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

## 14. Design review, 15 Dec 2026
Review of the live site at 375, 1024 and 1440px. Findings and what changed:
- **Contrast:** muted text on the grey tiles was 4.40:1 (fails AA) → tiles removed from the Overview, `--text-muted` darkened, report tiles now white.
- **Headings:** the only H1 was hidden and headings skipped from H1 to H3 → visible H1 with the week's answer; H1 → H2 → H3 (week) → H4 (card).
- **Touch targets:** filter chips 36px, "View as table" 28px, "Source ↗" 21px → 44px on touch screens (40px+ on desktop), footer and wordmark links 44px.
- **Colour:** AI-feature violet was hard to tell from launch blue in stacked bars → rose `#BE185D`.
- **Phone layout:** the first update started about 2.5 screens down, below tiles and charts → feed directly after the lead; sticky filter bar; charts last.
- **Empty-looking chart:** "AI features by company" was one bar → "Activity by company" grid.
- **Flag emoji** rendered as "AT" on Windows → market in words.
- **Headlines in mixed case** come from the extraction prompt → prompt now asks for sentence case (applies to new runs).

