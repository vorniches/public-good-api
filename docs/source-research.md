# Source research

State of the sources as checked on 2026-12-05. Every statement is marked:

- **Verified**: confirmed by a direct request or by parsing a downloaded file on 2026-12-05.
- **Assumption**: plausible, not confirmed.
- **Open**: needs a decision or an answer from a third party.

Russian text in this document is limited to verbatim source values: names of programs, organizations and territories, page labels and short quotes that importers have to match exactly. All descriptions are in English.

The research scripts and downloaded files lived in a temporary scratch directory and are not part of the repository. The numbers below can be reproduced by the importers planned in [master-plan.md](master-plan.md).

---

## 1. X5 Navigator — https://x5region.ru/

### What it is

A Tilda-built site titled "Навигатор Х5 — отчёт о вкладе в развитие регионов России, 2025". It describes X5 social and infrastructure programs and X5 activity per region. Content covers one reporting year (2025).

### Inventory

| Item | Finding | Status |
|---|---|---|
| Project catalog | Homepage claims 21 projects: 16 have their own page on this site, 5 are grouped under "Большая полка" (4 names visible: Фермерские островки, Академия фермеров, Агроагрегатор, Агроконтракт) and link out to bolshayapolka.ru | Verified |
| Region catalog | 75 region slugs in the navigation JS (`regions: [{ name, url }]`). 72 pages return 200; `/vologda`, `/bashkortostan`, `/yaroslavl` return 404 although they are in the menu | Verified |
| Format | Static HTML, Tilda Zero Block: every label and number is a separately positioned element. No API. `sitemap.xml` returns 403. `robots.txt` allows all content pages | Verified |
| Granularity | Region (subject of the federation). No municipality or store level | Verified |
| Dates | No per-record dates. The reporting period is 2025 (stated in the footer and in the region blocks). All 88 pages carry the same Tilda publish timestamp in the CSS URL (`?t=1782462390`, 2026-06-26T08:26Z) | Verified |
| Identifiers | URL slugs only (`/foodsharing`, `/tatarstan`). No territory codes, no INN | Verified |
| "Download report" button | `downloadUrl: '#'`: no report file is published | Verified |
| Rate limiting | Requests about 0.3 s apart got 403 from Tilda and nginx after the first few pages. With 5 s spacing every page succeeded | Verified |
| Reuse terms | Footer: "© ПАО «Корпоративный центр ИКС 5» Все права защищены". No open license | Open |

### How presence of a program in a region is expressed

Each project page has a "География" block that lists all 75 regions as chips. Presence is encoded only by the chip style:

- Some pages use an attribute: `data-style='green'` or `data-style='grey'`.
- Other pages (for example `/safety`) have no attribute; the CSS color is `#0f5a05` for present and `rgba(45,45,65,0.8)` for absent.
- Each page has legend chips that confirm the meaning, for example "Фудшеринг действует" (green) and "Фудшеринга пока нет" (grey).

A parser that reads the attribute and falls back to the CSS color extracted chips from all 16 project pages (1,230 chips). **Verified.**

Green chips compared with the counter on the homepage card:

| Project page | Green chips | Homepage card | Note |
|---|---|---|---|
| foodsharing | 7 | 7 | The page heading says "75 регионов, где работает фудшеринг" |
| certificates | 6 | 6 | |
| fish | 23 | 23 | |
| franchising | 35 | 37 | |
| buylocal | 72 | 73 | Kaliningrad chip missing; Moscow and Moscow oblast grey |
| Discounts | 74 | 75 | Kaliningrad chip missing |
| communities | 67 | 8 | Page text: "started in 2021 with 50 stores in 8 regions", now "5,000 stores in 68 regions"; heading: "75 regions" |
| 9 other pages | 75 | 75 | |

Conclusion: the chips are the only region-level evidence on the site. Counters and headings are separate claims and can contradict the chips and each other.

### Region pages

Each region page has blocks per project with 2025 figures, plus a "business presence" block (stores, employees, distribution centers, local suppliers). Example, `/moskva`: Фудшеринг 75 t of food, 68,774 beneficiaries; Корзина доброты 322.2 t for 301.5 thousand beneficiaries; Островки безопасности 133 people returned home; 2,221 stores; 54,638 employees. **Verified.**

Block headings found across 70 parsed region pages: Корзина доброты (69), Школа питания и «Здоровая Олимпиада» (about 69), Центры местного сообщества (64), Островки безопасности (62), Сбор вторсырья (55), Сбор помощи для бездомных животных (36), «Праздник на стол» (32), Зарядные станции (6), Фудшеринг (3: Moscow, Murmansk, Rostov). **Verified.**

Values and labels are separate elements, so they have to be paired by coordinates. Labels contain typos ("волотёра") and units vary ("тонн", "тысяч"). Automatic pairing works on the tested pages (Moscow, Tver, Yakutia) but needs human review before publication. **Verified** for the three pages, **Assumption** for the rest.

### Import method and change detection

- Fetch the 16 project pages and 75 region pages with at least 5 s between requests.
- Detect new projects or regions from the navigation JS list on the homepage.
- Detect changes by content hash per page; the Tilda `?t=` timestamp is a cheap first signal.

---

## 2. Vyruchaem charity fund — https://выручаем.рф/

### What it is

The X5 charity fund (Благотворительный фонд «Выручаем», INN 9722063172, OGRN 1237700854665, founder ПАО «Корпоративный центр ИКС 5»). **Verified** from the report page and the Ministry of Justice report.

### Inventory

| Item | Finding | Status |
|---|---|---|
| Site stack | Next.js frontend; Directus CMS on `api.выручаем.рф` | Verified |
| Sitemap | 217 URLs: `/news` (101), `/help` (102), `/promotions` (7), `/directions` (3), `/nko`, `/report2025`, `/about`, home | Verified |
| News volume | The CMS holds 303 news items: 295 published, 5 draft, 3 archived. The `/news` listing page links 290 of them. The sitemap lists only 101 | Verified |
| News HTML | Server-rendered: full text, Russian date ("11 ноября 2026"), `og:` meta. Checked on `/news/otchet-oktyabr-2026` | Verified |
| Directus API | `/items/news`, `/items/directions`, `/items/home`, `/items/nko` are readable without auth; other collections return 403. Fields of `news`: slug, title, status, type (`news`/`event`), date_created, date_updated, event_date_start/end, location_address, content_blocks | Verified |
| API robots | `api.выручаем.рф/robots.txt` is `Disallow: /`. The research made a small number of exploratory requests there. Regular import through the API is not covered by the robots rules | Verified |
| Main site robots | Allows everything except URLs with a query string and `/404/` | Verified |
| `/help` | Mostly personal birthday fundraisers (individuals' names). Not useful for this service and contains personal data | Verified |
| Annual report 2025 | `/report2025`: headline figures, finances, 12 monthly report PDFs for 2025, auditor's report PDF, Ministry of Justice activity report PDF | Verified |
| Ministry of Justice report 2025 | PDF with a text layer, parsable with `pdftotext -layout`. Section 5.2 lists projects with dates, target groups and the regions where they ran | Verified |
| Monthly report PDFs 2025 | The October PDF has no text layer; it needs OCR | Verified for one file |
| Partners | The report states 120 partner organizations (118 NGOs + 2 regional social protection offices). The page shows only 7 logos with names, no INN | Verified |
| Reuse terms | "© 2026 Благотворительный фонд «Выручаем». Все права защищены" | Open |

### Content types useful for the service

- Monthly reports (slugs `otchet-*`, about 20 items): numbers of people helped, organizations supported, campaign results.
- Campaign announcements and results, usually as pairs, for example `vyruchaem-vmeste-28-30-maya` (2026-05-27, "across the country") and `vyruchaem-vmeste-28-30-maya-itogi` (2026-06-16: almost 17 t of food, 44 regions, 297 stores).
- Grant contests run by the fund:
  - First grant contest for inclusion projects (results 2024-06-05): 14 winners listed by project title only, with no organization, INN or region.
  - «Отличные соседи», season 2 (results 2025-10-30): 128 applications from 48 regions, 47 projects funded, 3.2 million rubles. The winners list is a Google Drive PDF without a text layer.
- Program descriptions in `/directions`: Корзина доброты, Фудшеринг, Центры местного сообщества, Говорящий город, Островки безопасности, Школа питания, and others.

### Region information

- The Ministry of Justice report 2025, section 5.2, lists regions per project: Фудшеринг 11, «Выручаем вместе» 27, «Корзина доброты» 53, «Серебряный старт» 25, «Готовим будущее» St Petersburg and Nizhny Novgorod oblast, «Ясные рецепты» online / all of Russia, «Волонтерство — новый спорт» 75. **Verified.**
- News text mentions regions in free form. A naive dictionary match found region mentions in 130 of 295 news items, with obvious false positives ("Саха" matched "сахар"). Region extraction from text needs inflection-aware patterns and review. **Verified.**

### Import method and change detection

- Discover URLs from `sitemap.xml` (lastmod) and the `/news` listing page; fetch article HTML.
- Classify each item: announcement, results, monthly report, story or feedback, contest, event, other.
- The Ministry of Justice report is annual: a script produces a draft table, and a person reviews it before import.

---

## 3. Если быть точным — https://tochno.st/datasets

### What it is

An open-data platform about social problems in Russia. The catalog has 51 datasets. Every page has a Markdown version (append `.md`), and there is an `llms.txt`. **Verified.**

### Access rules

- `robots.txt` disallows `/api/`, `/map/`, `/indicators` for every client, and disallows the whole site for named AI crawlers (GPTBot, ClaudeBot, and others). `Content-Signal: search=yes, ai-input=yes, ai-train=no`. **Verified.**
- Data files are on Yandex Object Storage (`storage.yandexcloud.net/tochno-st-catalog/...`) and are linked from each dataset page. Listing the bucket is denied. **Verified.**
- The importer must use only the dataset pages and the published file links, never `/api/`.
- License: 43 datasets state "Creative Commons BY 4.0" in their citation block. 8 have no license line: allsettlements, alco, ndfl, rfsd, vpo, traffic_accidents, surveys, rcvs. **Verified** / **Open** for the 8.

### Versioning and change detection

- Most file URLs include a version (`.../data_regions_collection_102_v20260313/...`), so a new version means a new URL on the dataset page.
- Some use a `/latest/` path (pres_grants, housing_construction, permafrost, traffic_accidents); for these, `ETag` and `Last-Modified` from a HEAD request work. **Verified.**
- The sitemap has no `lastmod`, so poll `datasets.md` and the dataset `.md` pages.

### Datasets considered

| Dataset | Unit and level | Period | Keys | Size | Role |
|---|---|---|---|---|---|
| `pres_grants` | Grant application to the Presidential Grants Fund | 2017–2026 | INN, OGRN, region + OKTMO, `req_num`, link to президентскиегранты.рф | CSV zip 565 MB, 2.35 GB unpacked; 195,553 rows, 29 columns | v1 core |
| `regions_collection` | Region / federal district / country per year, 1,294 indicators from 19 Rosstat yearbooks | 2001–2025 | `object_oktmo`, `object_okato` | Parquet 9 MB, 1,969,010 rows | v1, selected indicators |
| `eldery_report` | Region per year, indicators on older people | 2014–2023 | OKTMO, OKATO | 4 MB CSV, 10,040 rows | v1 |
| `mun_demography` | Municipality (2,264 in 78 regions) per year | 2000–2024 | OKTMO | 6.5 MB CSV, 33,896 rows | v1 (comparable municipalities) |
| `settlements` | Settlement (2021 census) with coordinates | 2021 | OKTMO, OKATO, ISO 3166-2 region code, FIAS | 10 MB CSV, 21,507 rows | v1 reference |
| `allsettlements` | All settlements, municipalities, regions with coordinates | 2021 | OKTMO | 17 MB CSV zip, 176,215 rows | v1 reference (license line missing) |
| `bdmo` | Municipal statistics, 603 indicators | 2005–2026 | OKTMO | 15.6 GB full; per-section files available | Later, selected sections |
| `ndfl`, `budget_*`, `orphans`, `sme`, `rfsd` | Various | Various | OKTMO or INN | Up to several GB | Later candidates (`rfsd` can add NGO financials by INN) |

Details checked in `pres_grants`:

- Winner flag: 36,651 `True`, 158,855 `False`, 47 empty (all in "Второй конкурс 2026").
- The latest contest is "Второй конкурс 2026"; the latest application date is 2026-03-16. The page says the dataset is updated monthly; the file's `Last-Modified` is 2026-09-01.
- `region` and `oktmo` are the organization's region (always region level, `level = регион`). Project geography is free text in `pj_geo` ("Самара, Чапаевск, Новокуйбышевск").
- 47,385 distinct INNs; 10,159 of them appear with more than one spelling of the organization name.
- The dataset holds applications and the winner flag. It has no project reports, so it cannot show that a project was carried out.

Details checked in `regions_collection`: 87 region objects, including the composite pairs "Архангельская область (с/без автономного округа)" and "Тюменская область (с/без автономных округов)". The poverty indicator ("Численность населения с денежными доходами ниже границы бедности / величины прожиточного минимума", percent) runs to 2024.

---

## 4. Cross-source links checked on real records

| # | Link | Basis | Result |
|---|---|---|---|
| 1 | Fund ↔ its grant application | INN 9722063172 | `26-1-010620` «Ясные рецепты», Первый конкурс 2026, winner, 990,000 ₽. Matches fund news `jasnye-recepty-pobedili-v-konkurse-fonda-prezidentskih-grantov` (2026-01-16, "990 000 рублей"). The same INN has `25-2-008417` «Обучающий курс по продовольственной помощи Выручаем вместе», Второй конкурс 2025, not a winner: an application that did not become a funded project |
| 2 | Program ↔ region, two sources | Region names → curated alias table | Фудшеринг 2025. X5 chips (7): Красноярский край, Москва, Мурманская, Ростовская, Рязанская, Свердловская, Челябинская. Fund Ministry of Justice report (11): Краснодарский край, Белгородская, Воронежская, Курская, Липецкая, Мурманская, Ростовская, Рязанская, Свердловская, Челябинская, Москва. 6 in common. "Красноярский" vs "Краснодарский" may be a typo on one side or a real difference in scope (store program vs fund project) |
| 3 | Program ↔ region, two sources | Same | Корзина доброты 2025. The Ministry of Justice report lists 53 regions. X5 region pages carry a Корзина доброты block with 2025 figures for about 70 regions; 21 regions appear only on X5 (for example Республика Саха (Якутия): 45 t; Карелия, Коми, Томская). Likely a scope difference: collections with partner NGOs vs collections run by the fund |
| 4 | Region ↔ statistics | X5 name → alias → OKTMO | Республика Тыва → 93000000 → share below the poverty line in 2024: 20.0%. Курская 6.3%, Рязанская 9.3%, Мурманская 5.9%, Карачаево-Черкесская 17.1%, Тверская 6.9% |
| 5 | Organization from fund text ↔ grants | Name only | The fund's October 2026 report names «Прекрасное далёко»; `pres_grants` has БФ «ПРЕКРАСНОЕ ДАЛЁКО», INN 2315208800, Краснодарский край, 10 applications, 5 wins. Candidate only: no INN in the fund text |
| 6 | Contest partners ↔ grants | Exact unique name | «Добрый город Петербург» (INN 7802237399) and «Хорошие истории» (INN 6315015957) co-run «Отличные соседи» according to the fund news and the X5 communities page. Each name maps to exactly one INN in `pres_grants`. Probable, not confirmed by an identifier |
| 7 | Announcement ↔ results | Slug and title | `vyruchaem-vmeste-28-30-maya` → `vyruchaem-vmeste-28-30-maya-itogi` |

### Region name aliases that a plain string match misses

| X5 | Statistics and grants | Ministry of Justice report |
|---|---|---|
| Республика Северная Осетия | Республика Северная Осетия — Алания | Республика Северная Осетия – Алания |
| Республика Удмуртия | Удмуртская Республика | Удмуртская Республика |
| Чувашская Республика | Чувашская Республика | Чувашская Республика – Чувашия |
| Ханты-Мансийский АО | Ханты-Мансийский автономный округ — Югра | ХМАО |
| Еврейская АО | Еврейская автономная область | Еврейская автономная область |
| Тюменская область | Тюменская область (без автономных округов) | Тюменская область |
| Москва | Москва | Город Москва |

## 5. Duplicates, ambiguity, different granularity

- **Same name, different organizations.** "Банк еды РУСЬ" (a logo in the fund report) is three legal entities in `pres_grants`: Moscow 7708240852, St Petersburg 7838111135, Chelyabinsk 7447297650. "Старость в радость" is several regional organizations with their own INNs (Moscow 7710479486, Stavropol 2634105310, Rostov 6165214213, and others).
- **Same organization, different spellings.** 10,159 INNs in `pres_grants` have more than one name spelling.
- **Same place name, different places.** "Усолье": г. Усолье, Пермский край (OKTMO 57708000001) and Усолье-Сибирское, Иркутская область (25736000001). The fund's 2024 contest winner «Усолье на ладони» cannot be placed without more information.
- **Cities split into parts.** `settlements` stores some cities by district (Novorossiysk appears with a district-level population of 35,466), so a city's total needs aggregation or the municipality-level dataset.
- **Composite regions.** Statistics have Arkhangelsk and Tyumen oblasts with and without their autonomous okrugs; X5 lists Тюменская область, ХМАО and ЯНАО separately.
- **Coverage differs by source.** X5 covers 75 regions; statistics cover 87 subjects; grants also include ДНР, ЛНР, Запорожская and Херсонская области and "Иные территории, включая Байконур".
- **Levels differ.** X5 data is regional, for 2025. Fund news is national or narrative. Grants carry the organization's region plus free-text project geography. Statistics are regional and municipal with their own reference years (poverty up to 2024).
- **Absence is not evidence.** A grey X5 chip is X5's own statement for 2025. A missing record in any source means only that we found no record.
- **Two kinds of dates.** The period a fact describes (report year 2025, event date, statistics year) is a different field from the time we fetched it.

## 6. Open questions and their resolution

Status as of 2026-12-05, after the decisions in [master-plan.md](master-plan.md), section 11.

1. **Reuse rights for X5 and fund content.** Resolved: everything collected may be republished (decision 2).
2. **Fund API.** Resolved: not used; the fund is imported from the main site HTML (decision 3).
3. **Meaning of X5 region chips and counters.** Resolved for v1: presence comes from green chips only; counters are not imported. Still open as a data-quality note: "Красноярский край" in the foodsharing list may be a typo for "Краснодарский край"; the chip is published as X5 states it.
4. **tochno.st licenses.** Resolved: `settlements` (CC BY 4.0) is used instead of `allsettlements`.
5. **Personal data in grant texts.** Resolved: no application texts are stored (decision 4).
6. **`pres_grants` update cadence.** Informational: checked weekly; the file was last modified 2026-09-01.
7. **Fund partner list.** Not pursued in v1; listed as not answerable in the master plan, section 2.
8. **OCR.** Resolved: not done; image PDFs are stored as links (decision 5).
9. **Network location.** Open: whether the sources answer GitHub-hosted runners. Checked at the start of implementation (master plan, Phase 0).

---

## 7. Additional sources found through the contest thread

Checked on 2026-12-05 while reviewing the projects submitted in the comments to the X5 contest post (habr.com/ru/companies/X5Tech/articles/1111190/). Neither the post nor the contest rules propose data sources; the sources below come from the submitted projects.

### 7.1 X5 press center — https://esg.x5.ru/ru/news/ (approved for v1)

| Item | Finding | Status |
|---|---|---|
| What | X5 ESG press releases: program results, campaigns, awards | Verified |
| Volume and period | 944 items, 2019-03-25 to 2026-12-01 | Verified |
| Format | Gatsby static JSON: `https://esg.x5.ru/page-data/ru/news/page/{n}/page-data.json`, 10 items per page, 95 pages. Each item: id, slug, pubDate, titleRu, contentRu (HTML), pdfRu link, `program` tag | Verified |
| Program tags | Each item carries an X5 ESG program, for example "Продовольственная помощь" (food-aid), "Забота о детях" (childcare), "Корпоративное волонтёрство", "Общая новость" | Verified |
| Granularity | Text with region and city figures. Example `080825_ru.pdf`: Корзина доброты, first half of 2025, 429 t, 2,322 stores; Воронеж 22,862 kg, Санкт-Петербург 20,654 kg, Москва 16,098 kg, Тула 15,231 kg, Ижевск 14,806 kg | Verified |
| Robots | `/robots.txt` returns the site's HTML shell, so no robots rules are published | Verified |
| Reuse terms | Not stated on the pages checked | Open |
| Change detection | Page 1 of the JSON list; new ids and pubDate | Assumption (to be confirmed by a second fetch) |
| Map of initiatives | `/ru/map-initiatives/` shows promotions with store points (city, address, coordinates), loaded at runtime; the data endpoint was not found | Open |

Why it matters: the Navigator covers one year (2025) at region level; the press center adds X5 program results over time and at city level, with X5's own program tags.

### 7.2 Candidates not taken into v1

| Source | What it gives | Decision |
|---|---|---|
| Корзина доброты store tables (Google Sheets linked from fund announcements) | One table per campaign: stores, addresses, dates; some with the SAP store code. 13 tables linked from September 2025 to December 2026; 7 older ones checked, all still downloadable as CSV | Excluded from v1 (user decision). Useful only for town-level questions |
| X5 stores from OpenStreetMap (Overpass API, ODbL) | Store points with coordinates | Later, if town-level store presence is needed |
| Fund Telegram channel (t.me/s/vyruchaem) | Public feed with dates | Later; overlap with the fund site news not checked |
| Rosstat / EMISS directly | Fresher regional indicators (poverty 2025, minimal food basket cost, average prices) | Not now: tochno.st covers the needed indicators; one contest project reports rosstat.gov.ru unreachable from its network |
| x5.ru "Где мы работаем" | Stores by federal district | Not needed: Navigator region pages give stores per region |
| Retail prices (Едадил, unofficial 5ka API), nutrition databases | Product prices and nutrients | Out of scope |
