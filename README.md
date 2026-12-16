# Fintech Radar

An AI agent that checks 16 European neobanks, neo-brokers and fintech platforms every week and reports what changed for their customers.

**Live dashboard:** https://domenico-vitolo.github.io/Fintech-Radar/ · **Weekly reports (web + PDF):** https://domenico-vitolo.github.io/Fintech-Radar/reports/

![Overview page: weekly metrics, filters, charts and the update feed](docs/screenshots/overview-desktop.png)

## The problem

Product teams in banking need to know what neobanks, neo-brokers and new digital players are shipping. Today that usually means visiting every competitor's newsroom, blog and app store page by hand each week, reading past the marketing, hiring and funding news, and writing summaries. It's slow, updates get missed and nobody tracks trends over time.

**Hypothesis:** an AI agent can do the checking, reading, filtering and summarizing on its own, and give a product team a reliable, sourced weekly picture of the market.

## How it works

Every Monday at 06:00 Vienna time a GitHub Actions workflow:

1. **Collects** last week's new items from each company's newsroom or RSS feed and its App Store release notes (Austrian store). Pages are read with Jina Reader, with Firecrawl as the fallback for pages Jina can't read.
2. **Extracts** each item with Gemini Flash-Lite into a fixed schema: is it a customer-facing change, and if so its type (product launch, AI feature, pricing change, UX change), topic, markets and a short summary in its own words.
3. **Filters** the noise (marketing, hiring, funding, partnerships without customer impact, bug fixes) and merges duplicates, including the same release published in two languages. Every dropped item is kept with its reason.
4. **Writes the report** with one Gemini Flash call: executive summary, AI tracker, pricing changes, topic deep dives and trends. A validator checks the result: every claim must point to a stored update with a source link, and a trend must name at least two companies. Numbers (metrics, charts) come from the data, not from the model.
5. **Publishes** the dashboard and the report (web page + PDF) to GitHub Pages and commits the data to this repo, so every week is versioned.

A second run at 12:00 finishes the week if the first one was cut short (for example by the free plan's daily limit). If a run fails, the previous site stays online.

| ![Weekly report](docs/screenshots/report-desktop.png) | ![Overview on a phone](docs/screenshots/overview-phone.png) |
|---|---|
| Weekly report: every claim links to its source (↗) | Works on phone and laptop |

## Monitored companies

| Category | Company | Home |
|---|---|---|
| Neobank | Revolut | UK / LT | 
| Neobank | N26 | DE |
| Neobank | bunq | NL | 
| Neobank | Monzo | UK | 
| Neobank | Starling | UK |
| Neobank | Vivid | DE | 
| Neo-broker | Trade Republic | DE | 
| Neo-broker | Scalable Capital | DE | 
| Neo-broker | Trading 212 | UK / BG | 
| Neo-broker | eToro | IL / CY | 
| Neo-broker | Bitpanda | AT | 
| Neo-broker | flatexDEGIRO | DE | 
| Platform | Wise | UK | 
| Platform | Klarna | SE | 
| Platform | PayPal | US | 
| Platform | Raisin | DE | 


## Sources

Public sources only, read at low volume, with robots.txt and terms respected:

- **Company newsrooms and blogs**, read as text (Jina Reader; Firecrawl as fallback for JavaScript-heavy or bot-protected pages and PDF press releases).
- **RSS / Atom feeds** where a company publishes one (bunq, Starling, eToro, PayPal).
- **App Store release notes** via Apple's public iTunes Lookup API (Austrian store), for all 16 companies.

Scalable Capital and Trading 212 are followed through the App Store only: Scalable's newsroom lists press coverage by other outlets rather than its own announcements, and Trading 212 has no public newsroom. Every update links to its original source; only short summaries are published, never full articles.

## Cost

| Item | Cost |
|---|---|
| GitHub (repo, Actions, Pages) | Free |
| Gemini API: Flash-Lite for extraction, Flash for the report (free plan, separate project with no billing) | €0 |
| Firecrawl (free plan, used only as fallback: ~5–30 credits a week of 1,000 a month) | €0 |
| Jina Reader, iTunes Lookup API | Free, no key |
| **Total** | **€0** |

A typical week uses 10–25 Flash-Lite calls and 1 Flash call, far below the free plan's daily limits. On the free plan Google may use submitted content to improve its products; every input here is a public web page.

## Quality control

- **Human review before launch.** Weekly Reports #1–#4 (the 4-week backfill, W47–W50 2026) were read by the author against this checklist: (1) open every executive-summary link and check the claim against the source; (2) each trend names at least two companies; (3) nothing reads as invented or exaggerated; (4) the PDF looks right.
- **Automatic checks every run:** a validator rejects report claims that don't point to a stored, sourced update; metrics are computed from the data; dropped items are kept with their reason and shown in the report ("filtered out").
- **Tests:** 212 offline tests (`pytest`) with a fake Gemini and recorded sources, run in CI on every push.



## Disclaimer

Fintech Radar is an independent personal project. It isn't affiliated with or endorsed by any company it monitors. All information comes from public sources; summaries are AI-generated and may contain errors. Always check the linked source.

Company names are used only to identify the companies; no logos or brand assets are used. Code under the [MIT License](LICENSE).
