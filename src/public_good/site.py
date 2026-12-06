"""Public pages and discovery documents for people and agents.

One Markdown source per page is served as HTML (the canonical URL), as Markdown at
`<page>.md` and on `Accept: text/markdown`, so both representations carry the same
facts. The same module publishes llms.txt, robots.txt, the sitemap, the RFC 9727 API
catalog, the ARD catalog (v0.91) and the MCP server card (SEP-2127), all derived from
the constants below. Page text is Russian, like the rest of the user-facing docs.
"""

from __future__ import annotations

import html
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response

BASE_URL = os.environ.get("PG_PUBLIC_URL", "https://api.grm.sh").rstrip("/")
REPO_URL = "https://github.com/vorniches/public-good-api"
RELEASES_URL = f"{REPO_URL}/releases/latest"
ISSUES_URL = f"{REPO_URL}/issues"
STATIC = Path(__file__).parent / "static"

MCP_TOOLS = (
    "search",
    "get_territory_profile",
    "get_program_coverage",
    "find_organizations",
    "list_grants",
    "compare_territories",
    "get_document",
    "get_sources_and_freshness",
)
SERVER_CARD_NAME = "sh.grm.api/public-good"
SERVER_CARD_VERSION = "1.0.0"
SERVER_CARD_SCHEMA = "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json"
API_CATALOG_PROFILE = "https://www.rfc-editor.org/info/rfc9727"
OPENAPI_TYPE = "application/vnd.oai.openapi+json"

REPRESENTATIVE_QUERIES = [
    "Какие программы X5 есть в Республике Тыва и каких нет?",
    "Где работает Фудшеринг и какие итоги о нём опубликованы?",
    "Какие организации Мурманской области выигрывали президентские гранты на гуманитарную помощь?",
    "Сравни уровень бедности и число победивших заявок в Тыве и Курской области",
]

CAVEATS_MD = """\
1. **Отсутствие записи не означает отсутствия деятельности.** Это значит только, что в
   источниках сервиса сведений не найдено.
2. **Заявка на грант не означает реализованный проект.** Набор «Если быть точным»
   публикует заявки и признак победы, но не отчёты о выполнении. Сервис отдаёт только
   победившие заявки."""

FOOTER_MD = (
    "[Главная](/) · [О проекте](/about) · [Контакты](/contact) · "
    "[Конфиденциальность](/privacy) · [Доступ и стоимость](/pricing) · "
    "[Документация API](/docs) · [llms.txt](/llms.txt)"
)


@dataclass(frozen=True)
class Page:
    path: str  # canonical HTML path
    md_path: str
    title: str
    description: str
    body: str  # Markdown; {base} is replaced with BASE_URL

    def markdown(self) -> str:
        return self.body.replace("{base}", BASE_URL).strip() + "\n"

    def markdown_document(self) -> str:
        """The Markdown representation: front matter, then the same body as the HTML."""
        front = (
            f"---\ntitle: {json.dumps(self.title, ensure_ascii=False)}\n"
            f"description: {json.dumps(self.description, ensure_ascii=False)}\n"
            f"canonical: {BASE_URL}{self.path}\nlang: ru\n---\n\n"
        )
        return front + self.markdown()


HOME = Page(
    path="/",
    md_path="/index.md",
    title="Public Good API — открытая база об общественно полезных инициативах в России",
    description=(
        "Программы X5, фонд «Выручаем», президентские гранты и региональная статистика "
        "в одной базе с источником у каждой записи: REST API, MCP-сервер и дамп. "
        "Бесплатно, без регистрации."
    ),
    body="""\
# Public Good API

Открытая обновляемая база данных об общественно полезных инициативах в России. У каждой
записи указан источник. Данные доступны как REST API, как MCP-сервер для ИИ-агентов и как
версионированный дамп (SQLite и Parquet). Доступ бесплатный, без регистрации и ключей.

## Что внутри

- **X5**: Навигатор X5 (x5region.ru) — проекты и регионы, где они есть; пресс-центр
  esg.x5.ru — пресс-релизы с 2019 года.
- **Благотворительный фонд «Выручаем»** (выручаем.рф) — новости и направления фонда.
- **«Если быть точным»** (tochno.st) — победившие заявки Фонда президентских грантов,
  региональная статистика, муниципальная демография, справочник населённых пунктов.

База хранит утверждения источников, а не единую «истину». У каждой записи есть источник
(`source_name`, `source_url`), период (`period`) и время загрузки (`fetched_at`); у связей
между записями — способ связи (`basis`) и уровень уверенности (`confidence`). Если
источники расходятся, сервис показывает обе версии и не выбирает.

## Для кого

Для исследователей, журналистов, фондов и НКО, разработчиков карт и мониторингов, а также
для ИИ-агентов, которым нужны проверяемые ответы о программах, грантах и регионах: что
делает X5 в регионе, где работает программа, выигрывала ли организация грант, как регионы
выглядят рядом по статистике.

## Как получить данные

- **REST API** — `{base}/v1`, только чтение, ответы в JSON, постраничные списки.
  Интерактивная документация: [/docs](/docs), описание OpenAPI 3.1:
  [/openapi.json](/openapi.json).
- **MCP-сервер** — streamable HTTP по адресу `{base}/mcp`, без авторизации. Инструменты:
  `search`, `get_territory_profile`, `get_program_coverage`, `find_organizations`,
  `list_grants`, `compare_territories`, `get_document`, `get_sources_and_freshness`.
- **Дамп** — SQLite с полнотекстовым поиском и Parquet в
  [GitHub Releases]({releases}), с манифестом и SHA-256 каждого файла.

```
curl "{base}/v1/territories/r-93000000"
curl "{base}/v1/programs/foodsharing"
claude mcp add --transport http public-good {base}/mcp
```

## Две оговорки

{caveats}

## О сервисе

Исходный код, расписание обновлений и описание данных — в
[репозитории на GitHub]({repo}). Подробнее: [о проекте](/about),
[контакты](/contact), [конфиденциальность](/privacy), [доступ и стоимость](/pricing).
""".replace("{caveats}", CAVEATS_MD)
    .replace("{releases}", RELEASES_URL)
    .replace("{repo}", REPO_URL),
)

ABOUT = Page(
    path="/about",
    md_path="/about.md",
    title="О проекте — Public Good API",
    description="Что такое Public Good API, кто его делает, откуда берутся данные и как они "
    "обновляются.",
    body="""\
# О проекте

Public Good API собирает в одну базу открытые сведения об общественно полезных
инициативах в России: программы X5 по Навигатору X5 и пресс-центру esg.x5.ru, новости и
направления благотворительного фонда «Выручаем», а также наборы данных «Если быть
точным» — победившие заявки Фонда президентских грантов, региональную статистику,
муниципальную демографию и справочник населённых пунктов.

## Кто делает

Проект с открытым исходным кодом. Его ведёт автор репозитория
[vorniches/public-good-api]({repo}) на GitHub; там же код сборки, сервера и
планы развития. Сервис не связан с X5, фондом «Выручаем» или проектом «Если быть
точным» и не говорит от их имени: он только пересказывает опубликованные ими сведения
со ссылкой на каждую запись.

## Как устроены данные

Сервис хранит утверждения источников, а не единую «истину». Каждая запись несёт
источник, точный адрес, описываемый период и время загрузки. Связи между записями
(например, упоминание программы в пресс-релизе или организации в новости фонда) помечены
способом связи и уровнем уверенности; слабые совпадения по названию скрыты, пока их не
запросят явно. Если источники расходятся, ответ показывает обе версии.

## Как обновляется

Раз в неделю (понедельник, 03:17 UTC) автоматическая сборка проверяет все источники,
загружает изменения и публикует новый выпуск данных в GitHub Releases с манифестом и
SHA-256 файлов. Сервер раз в час проверяет, нет ли нового выпуска, сверяет контрольные
суммы и переключается на него без остановки. Версия данных и свежесть каждого источника:
[/v1/meta](/v1/meta).

## Две оговорки

{caveats}
""".replace("{caveats}", CAVEATS_MD).replace("{repo}", REPO_URL),
)

CONTACT = Page(
    path="/contact",
    md_path="/contact.md",
    title="Контакты — Public Good API",
    description="Как сообщить об ошибке в данных или в работе Public Good API.",
    body="""\
# Контакты

Связаться с автором проекта можно через задачи (issues) репозитория на GitHub:
[{issues}]({issues}). Отдельной почты или формы обратной связи у сервиса нет.

## Ошибка в данных

Сервис не исправляет данные источников вручную, а показывает то, что они опубликовали.
Прежде чем сообщать об ошибке, откройте `source_url` записи: если ошибка есть и там,
она в источнике, и исправить её может только его владелец (X5, фонд «Выручаем» или
«Если быть точным»). Если источник верен, а сервис показывает другое, создайте задачу и
укажите:

- адрес запроса к API или имя инструмента MCP с аргументами;
- id записи и её `source_url`;
- что ожидали увидеть и что получили;
- версию данных из [/v1/meta](/v1/meta).

## Ошибка в работе API или MCP

Опишите запрос, код ответа и текст ошибки. Для MCP укажите клиент (например, Claude Code
или Claude Desktop) и вызов инструмента. Не прикладывайте к задаче личные данные: задачи
на GitHub публичны.
""".replace("{issues}", ISSUES_URL),
)

PRIVACY = Page(
    path="/privacy",
    md_path="/privacy.md",
    title="Конфиденциальность — Public Good API",
    description="Какие данные о запросах обрабатывает Public Good API, где и как долго.",
    body="""\
# Конфиденциальность

Public Good API не требует регистрации, не выдаёт ключей, не ставит cookie и не
подключает аналитику или трекеры. Сервис только отвечает на запросы чтения.

## Что обрабатывается при запросе

- **Cloudflare.** Запросы к {base} проходят через Cloudflare: он завершает TLS и
  передаёт запрос на сервер. Cloudflare обрабатывает IP-адрес и сведения о запросе по
  своей [политике конфиденциальности](https://www.cloudflare.com/privacypolicy/).
- **Журналы сервера.** Веб-сервер nginx и само приложение пишут стандартные журналы
  доступа: время, IP-адрес, метод и адрес запроса со строкой параметров, код ответа,
  User-Agent. Тело запросов, в том числе вызовы MCP, в журналы не пишется. Журналы
  приложения ограничены по объёму (три файла по 10 МБ) и перезаписываются по кругу;
  журналы nginx удаляются по стандартной ротации сервера. Журналы используются только
  для диагностики и никому не передаются.
- **MCP.** Сервер MCP работает без сессий: каждый вызов обрабатывается отдельно, история
  вызовов не хранится.

## Какие данные хранит база

База содержит только сведения, которые источники опубликовали открыто: программы,
пресс-релизы, новости, победившие заявки на гранты (с названиями и ИНН организаций) и
статистику. Данных о пользователях сервиса в базе нет.

## Вопросы

Вопросы о данных и их обработке — через задачи репозитория:
[{issues}]({issues}).
""".replace("{issues}", ISSUES_URL),
)

PRICING = Page(
    path="/pricing",
    md_path="/pricing.md",
    title="Доступ и стоимость — Public Good API",
    description="Public Good API бесплатен: без тарифов, регистрации и ключей.",
    body="""\
# Доступ и стоимость

Public Good API бесплатен. Тарифов, платных планов, регистрации и ключей нет; REST API,
MCP-сервер и дамп доступны анонимно.

- **REST API** — `{base}/v1`: 0 ₽, без ключа.
- **MCP-сервер** — `{base}/mcp`: 0 ₽, без авторизации.
- **Дамп** (SQLite и Parquet) — [GitHub Releases]({releases}): 0 ₽.

Сервис не устанавливает собственных лимитов на число запросов. Для массовой выгрузки
удобнее скачать дамп: он содержит те же записи, что и API, и обновляется раз в неделю.

## Условия использования данных

Данные принадлежат источникам и используются на их условиях: X5 (x5region.ru, esg.x5.ru),
благотворительный фонд «Выручаем» (выручаем.рф) и «Если быть точным» (tochno.st).
Условия каждого источника перечислены в файле
[ATTRIBUTION.md]({releases_dl}/ATTRIBUTION.md) каждого выпуска. При публикации ссылайтесь
на исходный источник записи (`source_url`).
""".replace("{releases}", RELEASES_URL).replace(
        "{releases_dl}", f"{REPO_URL}/releases/latest/download"
    ),
)

PAGES = (HOME, ABOUT, CONTACT, PRIVACY, PRICING)


# Markdown to HTML ----------------------------------------------------------------------
# A small renderer for the subset the pages use: headings, paragraphs, lists, fenced
# code, inline code, bold and links.

_INLINE = re.compile(r"`([^`]+)`|\*\*(.+?)\*\*|\[([^\]]+)\]\(([^)]+)\)")


def _inline(text: str) -> str:
    out, pos = [], 0
    for m in _INLINE.finditer(text):
        out.append(html.escape(text[pos : m.start()], quote=False))
        code, bold, label, href = m.groups()
        if code is not None:
            out.append(f"<code>{html.escape(code, quote=False)}</code>")
        elif bold is not None:
            out.append(f"<strong>{_inline(bold)}</strong>")
        else:
            out.append(f'<a href="{html.escape(href)}">{_inline(label)}</a>')
        pos = m.end()
    out.append(html.escape(text[pos:], quote=False))
    return "".join(out)


def markdown_to_html(md: str) -> str:
    lines = md.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            code = html.escape("\n".join(lines[i + 1 : j]), quote=False)
            out.append(f"<pre><code>{code}</code></pre>")
            i = j + 1
        elif m := re.match(r"(#{1,3}) (.*)", line):
            level = len(m.group(1))
            out.append(f"<h{level}>{_inline(m.group(2))}</h{level}>")
            i += 1
        elif re.match(r"(- |\d+\. )", line):
            tag = "ul" if line.startswith("- ") else "ol"
            items: list[str] = []
            while i < len(lines) and lines[i].strip():
                if re.match(r"(- |\d+\. )", lines[i]):
                    items.append(re.sub(r"^(- |\d+\. )", "", lines[i]))
                else:
                    items[-1] += " " + lines[i].strip()
                i += 1
            lis = "".join(f"<li>{_inline(item)}</li>" for item in items)
            out.append(f"<{tag}>{lis}</{tag}>")
        else:
            para: list[str] = []
            while i < len(lines) and lines[i].strip() and not lines[i].startswith(("#", "```")):
                para.append(lines[i].strip())
                i += 1
            out.append(f"<p>{_inline(' '.join(para))}</p>")
    return "\n".join(out)


# Structured data -----------------------------------------------------------------------


def json_ld() -> dict:
    creator = {
        "@type": "Person",
        "name": "vorniches",
        "url": "https://github.com/vorniches",
        "sameAs": ["https://github.com/vorniches"],
        "description": "Автор и сопровождающий проекта Public Good API.",
    }
    free = {"@type": "Offer", "price": "0", "priceCurrency": "RUB"}
    return {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "WebAPI",
                "@id": f"{BASE_URL}/#api",
                "name": "Public Good API",
                "url": f"{BASE_URL}/",
                "description": HOME.description,
                "inLanguage": "ru",
                "documentation": f"{BASE_URL}/docs",
                "provider": creator,
                "offers": free,
                "isAccessibleForFree": True,
                "sameAs": [REPO_URL],
            },
            {
                "@type": "Dataset",
                "@id": f"{BASE_URL}/#dataset",
                "name": "Public Good: общественно полезные инициативы в России",
                "description": (
                    "Программы X5, новости фонда «Выручаем», победившие заявки Фонда "
                    "президентских грантов, региональная статистика и муниципальная "
                    "демография с источником у каждой записи."
                ),
                "url": f"{BASE_URL}/",
                "inLanguage": "ru",
                "isAccessibleForFree": True,
                "creator": creator,
                "spatialCoverage": {"@type": "Country", "name": "Россия"},
                "distribution": [
                    {
                        "@type": "DataDownload",
                        "encodingFormat": "application/vnd.sqlite3",
                        "contentUrl": f"{REPO_URL}/releases/latest/download/public-good.sqlite.gz",
                    },
                    {
                        "@type": "DataDownload",
                        "encodingFormat": "application/vnd.apache.parquet",
                        "contentUrl": f"{REPO_URL}/releases/latest/download/parquet.zip",
                    },
                ],
            },
        ],
    }


# Responses -----------------------------------------------------------------------------

STYLE = """\
body{font:17px/1.6 system-ui,-apple-system,"Segoe UI",sans-serif;max-width:46rem;
margin:0 auto;padding:1.5rem 1rem 3rem;color:#0f172a;background:#fff}
a{color:#15803d}code{background:#f1f5f9;padding:.1em .3em;border-radius:3px;font-size:.92em}
pre{background:#0f172a;color:#e2e8f0;padding:1rem;overflow-x:auto;border-radius:6px}
pre code{background:none;color:inherit;padding:0}h1{line-height:1.2}
nav,footer{font-size:.92rem;color:#475569}footer{margin-top:3rem;border-top:1px solid #e2e8f0;
padding-top:1rem}
@media (prefers-color-scheme:dark){body{background:#0b1120;color:#e2e8f0}a{color:#4ade80}
code{background:#1e293b}nav,footer{color:#94a3b8}footer{border-color:#1e293b}}
"""


def page_links(page: Page) -> str:
    return ", ".join(
        [
            f'<{page.md_path}>; rel="alternate"; type="text/markdown"',
            '</sitemap.xml>; rel="sitemap"; type="application/xml"',
            '</.well-known/api-catalog>; rel="api-catalog"',
            f'</openapi.json>; rel="service-desc"; type="{OPENAPI_TYPE}"',
            '</docs>; rel="service-doc"; type="text/html"',
            '</.well-known/ard.json>; rel="ard"; type="application/json"',
        ]
    )


def render_html(page: Page) -> str:
    canonical = BASE_URL + page.path
    ld = ""
    if page is HOME:
        data = json.dumps(json_ld(), ensure_ascii=False).replace("</", "<\\/")
        ld = f'<script type="application/ld+json">{data}</script>\n'
    return f"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<link rel="icon" href="data:,">
<title>{html.escape(page.title)}</title>
<meta name="description" content="{html.escape(page.description)}">
<link rel="canonical" href="{canonical}">
<link rel="alternate" type="text/markdown" href="{page.md_path}">
<link rel="ard" type="application/json" href="/.well-known/ard.json">
<link rel="api-catalog" href="/.well-known/api-catalog">
<link rel="service-desc" type="{OPENAPI_TYPE}" href="/openapi.json">
<meta property="og:type" content="website">
<meta property="og:site_name" content="Public Good API">
<meta property="og:title" content="{html.escape(page.title)}">
<meta property="og:description" content="{html.escape(page.description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{BASE_URL}/og.png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:locale" content="ru_RU">
<meta name="twitter:card" content="summary_large_image">
<style>{STYLE}</style>
{ld}</head>
<body>
<nav><a href="/">Public Good API</a> · <a href="/docs">Документация API</a> ·
<a href="/about">О проекте</a></nav>
<main>
{markdown_to_html(page.markdown())}
</main>
<footer>{_inline(FOOTER_MD)}</footer>
</body>
</html>
"""


def _accepts(request: Request) -> list[str]:
    """Media types of the Accept header, most preferred first (q-values honoured)."""
    ranked = []
    for n, part in enumerate(request.headers.get("accept", "").split(",")):
        fields = [f.strip() for f in part.split(";")]
        if not fields[0]:
            continue
        q = 1.0
        for f in fields[1:]:
            if f.startswith("q="):
                try:
                    q = float(f[2:])
                except ValueError:
                    q = 0.0
        if q > 0:
            ranked.append((-q, n, fields[0].lower()))
    return [t for _, _, t in sorted(ranked)]


def preferred(request: Request, offers: list[str]) -> str:
    """First offered type the client prefers; the first offer for */* or no header."""
    for t in _accepts(request):
        if t in offers:
            return t
        if t in ("*/*", "text/*"):
            return offers[0]
    return offers[0]


MARKDOWN = "text/markdown; charset=utf-8"


def page_response(p: Page, as_markdown: bool) -> Response:
    headers = {"Link": page_links(p), "Vary": "Accept"}
    if as_markdown:
        return Response(p.markdown_document(), media_type=MARKDOWN, headers=headers)
    return Response(render_html(p), media_type="text/html; charset=utf-8", headers=headers)


def llms_txt() -> str:
    tools = ", ".join(f"`{t}`" for t in MCP_TOOLS)
    queries = "\n".join(f"- {q}" for q in REPRESENTATIVE_QUERIES)
    return f"""\
# Public Good API

> Открытая база данных об общественно полезных инициативах в России (программы X5, фонд
> «Выручаем», президентские гранты, региональная статистика и муниципальная демография) с
> источником у каждой записи. REST API, MCP-сервер и дамп; бесплатно, без ключей.

## Когда использовать (when to use)

Используйте этот сервис, когда нужно проверяемо ответить на вопросы:

- какие программы X5 есть или отсутствуют в регионе и что о них опубликовано;
- где работает программа (например, Фудшеринг) и какие итоги и цифры о ней известны;
- выигрывала ли организация президентский грант (по ИНН или названию), какие заявки
  побеждали в регионе по теме;
- как регионы и муниципалитеты выглядят рядом по статистике (бедность, население и др.);
- что писал фонд «Выручаем» и связано ли это с грантами и программами X5.

Примеры запросов:

{queries}

## Когда не использовать (when not to use)

- Чтобы узнать, выполнен ли проект с грантом и чего он достиг: отчётов о выполнении в
  источниках нет, есть только победившие заявки.
- Чтобы утверждать, что деятельности нет: отсутствие записи значит только, что в
  источниках сведений не найдено.
- Для сведений на уровне магазинов и городов о программах X5: Навигатор X5 публикует
  только регионы.

## Как вызывать

- MCP (streamable HTTP, без авторизации): `{BASE_URL}/mcp`. Инструменты: {tools}.
  Начните с `search`, если не знаете id; территории и программы можно передавать по
  названию.
- REST: `GET {BASE_URL}/v1/...`, только чтение, JSON. Списки постраничные: передайте
  `next_cursor` в параметр `cursor`. Слабые совпадения скрыты, пока не передан
  `include_candidates=true`.
- В ответе указывайте источник записи (`source_name`, `source_url`) и период (`period`).
  Если источники расходятся, ответ содержит обе версии: приводите обе.

## Документация

- [Главная]({BASE_URL}/index.md): что это, для кого, как получить данные
- [Описание OpenAPI]({BASE_URL}/openapi.json): все операции REST с типами ответов
- [Интерактивная документация]({BASE_URL}/docs): Swagger UI для REST API
- [Карточка MCP-сервера]({BASE_URL}/mcp/server-card): адрес и транспорт MCP
- [Версия и свежесть данных]({BASE_URL}/v1/meta): версия выпуска, даты источников, ссылки на дамп
- [Дамп в GitHub Releases]({RELEASES_URL}): SQLite и Parquet с манифестом и SHA-256

## О сервисе

- [О проекте]({BASE_URL}/about.md): кто делает, как устроены и обновляются данные
- [Доступ и стоимость]({BASE_URL}/pricing.md): бесплатно, условия источников
- [Конфиденциальность]({BASE_URL}/privacy.md): что попадает в журналы и кто их обрабатывает
- [Контакты]({BASE_URL}/contact.md): задачи на GitHub
"""


def server_card() -> dict:
    return {
        "$schema": SERVER_CARD_SCHEMA,
        "name": SERVER_CARD_NAME,
        "version": SERVER_CARD_VERSION,
        "title": "Public Good API",
        "description": "Общественно полезные инициативы в России: X5, фонд «Выручаем», "
        "гранты, статистика",
        "websiteUrl": f"{BASE_URL}/",
        "repository": {"url": REPO_URL, "source": "github"},
        "remotes": [{"type": "streamable-http", "url": f"{BASE_URL}/mcp"}],
    }


def ard_catalog() -> dict:
    tags = ["open-data", "russia", "grants", "x5", "charity", "statistics"]
    return {
        "entries": [
            {
                "identifier": "urn:air:api.grm.sh:mcp:public-good",
                "displayName": "Public Good API (MCP)",
                "type": "application/mcp-server-card+json",
                "url": f"{BASE_URL}/mcp/server-card",
                "description": "MCP-сервер только для чтения: поиск, профили территорий, "
                "охват программ, организации и гранты, сравнение территорий.",
                "representativeQueries": REPRESENTATIVE_QUERIES,
                "tags": tags,
                "version": SERVER_CARD_VERSION,
            },
            {
                "identifier": "urn:air:api.grm.sh:api:public-good",
                "displayName": "Public Good API (REST)",
                "type": OPENAPI_TYPE,
                "url": f"{BASE_URL}/openapi.json",
                "description": "REST API только для чтения (/v1) с описанием OpenAPI 3.1.",
                "representativeQueries": REPRESENTATIVE_QUERIES,
                "tags": tags,
            },
        ]
    }


def api_catalog() -> dict:
    catalog = f"{BASE_URL}/.well-known/api-catalog"
    return {
        "linkset": [
            {"anchor": catalog, "item": [{"href": f"{BASE_URL}/v1"}]},
            {
                "anchor": f"{BASE_URL}/v1",
                "service-desc": [{"href": f"{BASE_URL}/openapi.json", "type": OPENAPI_TYPE}],
                "service-doc": [{"href": f"{BASE_URL}/docs", "type": "text/html"}],
                "status": [{"href": f"{BASE_URL}/healthz", "type": "application/json"}],
            },
        ]
    }


def sitemap_xml() -> str:
    urls = "".join(f"<url><loc>{BASE_URL}{p.path}</loc></url>" for p in PAGES)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{urls}</urlset>\n'
    )


ROBOTS_TXT = f"""\
User-agent: *
Allow: /

Sitemap: {BASE_URL}/sitemap.xml
"""

NOT_FOUND_MD = """\
# 404: страница не найдена

По этому адресу ничего нет. Полезные адреса:

- [Главная](/) и [её версия в Markdown](/index.md)
- [Документация REST API](/docs) и [описание OpenAPI](/openapi.json)
- [llms.txt](/llms.txt): карта сервиса для ИИ-агентов
- MCP-сервер: `/mcp` (streamable HTTP)
"""


# Routes --------------------------------------------------------------------------------

GET_HEAD = ["GET", "HEAD"]


def install(app: FastAPI, root_json) -> None:
    """Add the pages and discovery documents to `app` (before the MCP mount at /)."""

    def add(path: str, endpoint) -> None:
        app.add_api_route(path, endpoint, methods=GET_HEAD, include_in_schema=False)

    def html_route(p: Page):
        def endpoint(request: Request) -> Response:
            offers = ["text/html", "text/markdown"]
            if p is HOME:
                offers.append("application/json")
            kind = preferred(request, offers)
            if kind == "application/json":
                return JSONResponse(root_json(), headers={"Vary": "Accept"})
            return page_response(p, kind == "text/markdown")

        return endpoint

    def md_route(p: Page):
        def endpoint() -> Response:
            return page_response(p, as_markdown=True)

        return endpoint

    for p in PAGES:
        add(p.path, html_route(p))
        add(p.md_path, md_route(p))

    add("/llms.txt", lambda: Response(llms_txt(), media_type="text/plain; charset=utf-8"))
    add("/robots.txt", lambda: Response(ROBOTS_TXT, media_type="text/plain; charset=utf-8"))
    add("/sitemap.xml", lambda: Response(sitemap_xml(), media_type="application/xml"))
    add("/og.png", lambda: FileResponse(STATIC / "og.png", media_type="image/png"))

    def api_catalog_route() -> Response:
        return Response(
            json.dumps(api_catalog(), ensure_ascii=False),
            media_type=f'application/linkset+json; profile="{API_CATALOG_PROFILE}"',
            headers={"Link": f'<{BASE_URL}/.well-known/api-catalog>; rel="api-catalog"'},
        )

    add("/.well-known/api-catalog", api_catalog_route)
    add("/.well-known/ard.json", lambda: JSONResponse(ard_catalog()))
    add(
        "/mcp/server-card",
        lambda: Response(
            json.dumps(server_card(), ensure_ascii=False),
            media_type="application/mcp-server-card+json",
            headers={"Cache-Control": "public, max-age=3600"},
        ),
    )

    @app.middleware("http")
    async def helpful_not_found(request: Request, call_next):
        """Unknown paths get a 404 with links: JSON under /v1, Markdown elsewhere, not /mcp."""
        response = await call_next(request)
        if (
            response.status_code == 404
            and not request.url.path.startswith("/mcp")
            and response.headers.get("content-type", "").startswith("text/plain")
        ):
            if request.url.path.startswith("/v1/"):
                return JSONResponse(
                    {"detail": "Not Found", "docs": "/docs", "openapi": "/openapi.json"},
                    status_code=404,
                )
            return Response(NOT_FOUND_MD, status_code=404, media_type=MARKDOWN)
        return response
