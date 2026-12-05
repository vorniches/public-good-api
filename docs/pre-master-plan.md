# Pre-master-plan (temporary)

**Superseded on 2026-12-05 by [master-plan.md](master-plan.md).** Parts of this file describe options that were later dropped from v1 (Navigator region pages, the Ministry of Justice report, permission requests). Kept only as the plain-language record of the research.

A plain-language summary of what the research found, written before the full [master plan](master-plan.md). Details and evidence are in [source-research.md](source-research.md). This file is temporary; it will be folded into the master plan once the decisions are made.

---

## 1. All three sources go into v1, X5 through two channels

Each one gives something the others do not:

| Source | What it gives | Shape of the data |
|---|---|---|
| X5 Navigator (x5region.ru) | Which X5 programs run in which region; 2025 figures per region and per project | Web pages only: no files, no API |
| Fund «Выручаем» (выручаем.рф) | Results over time: monthly reports, campaign results, announcements; the official report to the Ministry of Justice with regions per project | Web pages and PDFs |
| tochno.st | Regional and municipal statistics (poverty, population); NGO grant applications with INN | Ready-made CSV and Parquet files |
| X5 press center (esg.x5.ru), added 2026-12-05 | X5 program results over time (2019–2026), often by city, with X5's own program tags | Structured JSON (944 press releases) plus PDFs |

---

## 2. X5: what is there and what tables we get from it

X5 has no ready tables, but its pages can be turned into tables by a program that reads them. The site has three kinds of pages.

**Project pages (16).** Each has a description (what, why, how), 2025 results (for example, foodsharing: 629 t of food, 433,918 recipients), and a list of all 75 regions where the regions with the project are colored green. The color is the only place on the site that says "this project runs in this region".

**Region pages (72 work, 3 return 404).** The richest part: 2025 figures per region. Example, Moscow: Корзина доброты 322.2 t for 301.5 thousand recipients; foodsharing 75 t for 68,774 recipients; Островки безопасности 133 people returned home; Школа питания 9,820 pupils; 2,221 stores; 54,638 employees; 838 new local suppliers.

**Homepage.** Catalog of projects with short descriptions and a region counter per project ("7 regions", "75 regions").

Tables we get from X5:

| Table | Rows | Example row |
|---|---|---|
| Projects | 16 | Фудшеринг · free transfer of food to people in need · x5region.ru/foodsharing |
| Project in region | 16 × 75 ≈ 1,200 | Фудшеринг · Мурманская область · runs · 2025 |
| Region figures | about 700 | Москва · Корзина доброты · food collected · 322.2 · t · 2025 |
| X5 in region | 72 | Москва · stores 2,221 · employees 54,638 |

Not taken: the 5 «Большая полка» projects. They have no pages on this site, only a link to bolshayapolka.ru.

---

## 3. Why X5 is harder than the other two

- tochno.st gives ready files: download and load.
- The fund gives pages and PDFs with simple markup.
- X5 gives only pages laid out like a picture: each number and its label are separate elements placed by coordinates, and "runs or not" is expressed only by color. The X5 parser is the most complex of the three.

---

## 4. How we keep X5 data current

1. If X5 redesigns the site, the parser breaks. The service keeps serving the last good data while the parser is fixed.
2. Requests must be slow (at least 5 s apart): fast requests get refused. This was observed during research.
3. Region figures are checked by a person on first import: the pages have typos and mixed units.
4. The data is a 2025 report and changes rarely. Check weekly; reload only when something changed.
5. The site says "all rights reserved". Publish facts and numbers with a link to X5, without copying texts or images. Ask X5 for permission separately.

---

## 5. Sources sometimes contradict each other and themselves

This is a property of the data, not a reason to drop a source.

- **Inside X5.** Foodsharing has 7 green regions, while the heading on the same page says "75 regions". Community centers: homepage counter 8, green regions 67, page text 68. Rule: count regions by the green marks; store counters as separate X5 statements.
- **Between X5 and the fund.** Foodsharing in 2025: X5 shows 7 regions, the fund's report to the Ministry of Justice lists 11; 6 are in both.

The service does not pick the "right" number. It shows both, each with its source link: "X5 says 7 (link), the fund says 11 (link)". For a journalist or a foundation this is useful in itself: it shows where sources disagree and leads to the original.

---

## 6. How sources link to each other

- **Reliable: by codes.** INN of an organization, OKTMO code of a territory. Example: the fund's INN 9722063172 leads to its winning grant application «Ясные рецепты» (990,000 ₽) in the presidential grants data, matching the fund's own news.
- **Unreliable: by name only.** "Банк еды РУСЬ" is three different organizations with three INNs. Such links are marked as unconfirmed and never merged automatically.
- **Region names** differ between sources ("Республика Удмуртия" vs "Удмуртская Республика"), so a reviewed alias table maps them to one territory code.
- **No record does not mean no activity**, and a grant application does not mean the project happened.

---

## 7. Where the session ended (2026-12-05)

**The service.** A reference database of who does what for people, and where, in Russia: programs and where they run, published results with dates and links, NGOs and their grant history, and territory statistics for comparison. Every fact keeps its source; when sources disagree, both versions are shown. Access through REST (OpenAPI), MCP and a versioned dump.

**Sources for v1.**

1. X5 Navigator: projects, region presence, 2025 figures by region.
2. X5 press center: results over time, often by city.
3. Fund «Выручаем»: news (announcements and results), monthly reports, the annual report to the Ministry of Justice with regions per project.
4. tochno.st: presidential grants (organizations with INN), regional and municipal statistics, settlements reference.

**Decided.**

- Корзина доброты store tables are not in v1: each covers one campaign and matters only for town-level questions.
- Sources found in the contest projects (OpenStreetMap stores, fund Telegram, Rosstat directly) are later candidates; retail prices and nutrition data are out of scope.
- Language: Russian for the README, API and MCP documentation and dump documentation; data in the source language; English for internal plans and identifiers.
- Commits in this project credit Claude as co-author.

**Decisions.** All agreed on 2026-12-05; the full list and the v1 scope per source are in [master-plan.md](master-plan.md), sections 3 and 11.
