"""REST API (master plan, phase 5) with the MCP server mounted at /mcp (phase 6).

Read-only, prefix /v1. Every route calls one function of queries.py; the MCP tools call
the same functions, so both give the same answers. The OpenAPI document is generated
from this module (`uv run public-good openapi`) and published with each release.
"""

from __future__ import annotations

import contextlib
import json
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Annotated, Any, Protocol

from fastapi import FastAPI, Query, Request
from fastapi import Path as PathParam
from fastapi.responses import JSONResponse

from . import models as m
from . import queries as q
from . import site

API_TITLE = "Public Good API"
API_VERSION = "1.0.0"
API_DESCRIPTION = """\
Открытая база данных об общественно полезных инициативах в России: программы X5
(Навигатор X5 и пресс-центр esg.x5.ru), благотворительный фонд «Выручаем» и наборы
данных «Если быть точным» (президентские гранты, региональная статистика, муниципальная
демография, справочник населённых пунктов).

База хранит утверждения источников, а не единую «истину». У каждой записи есть
`source_id`, `source_name`, `source_url`, `period` и `fetched_at`; у связей и упоминаний —
ещё `basis` (как сделана связь) и `confidence` (`identifier`, `curated`, `unique_name`,
`candidate`). Упоминания уровня `candidate` показываются только по запросу
(`include_candidates=true`). Если источники расходятся, ответ показывает обе версии.

Две оговорки:

1. Отсутствие записи не означает отсутствия деятельности: это значит только, что в
   источниках сведений не найдено.
2. Заявка на грант не означает реализованный проект: набор публикует заявки и признак
   победы, но не отчёты о выполнении. API отдаёт только победившие заявки.

Списки постраничные: передайте `next_cursor` из ответа в параметр `cursor`. Тот же набор
данных доступен целиком: https://github.com/vorniches/public-good-api/releases/latest
"""

TAGS = [
    {"name": "territories", "description": "Территории и их профили."},
    {"name": "programs", "description": "Программы и их охват по регионам."},
    {"name": "organizations", "description": "Организации (по ИНН из заявок на гранты)."},
    {"name": "grants", "description": "Победившие заявки Фонда президентских грантов."},
    {"name": "documents", "description": "Пресс-релизы X5, новости фонда, страницы проектов."},
    {"name": "statistics", "description": "Показатели и их значения."},
    {"name": "search", "description": "Полнотекстовый поиск."},
    {"name": "meta", "description": "Версия данных, свежесть источников, ссылки на дамп."},
]

ERRORS = {
    400: {"model": m.Error, "description": "Параметр не подходит (например, чужой cursor)."},
    404: {
        "model": m.Error,
        "description": "Запись не найдена (это не означает отсутствия деятельности).",
    },
}


class DatabaseSource(Protocol):
    def get(self) -> q.Database: ...


class StaticDatabase:
    """A fixed local file (tests, `serve --db`)."""

    def __init__(self, path: Path | str) -> None:
        self.db = q.Database(path)

    def get(self) -> q.Database:
        return self.db

    def start(self) -> None:
        pass

    def stop(self) -> None:
        self.db.close()


Limit = Annotated[
    int, Query(ge=1, le=q.MAX_LIMIT, description="Сколько записей вернуть на странице.")
]
Cursor = Annotated[str | None, Query(description="`next_cursor` из предыдущего ответа.")]
Candidates = Annotated[
    bool,
    Query(description="Показать и упоминания уровня `candidate` (слабые совпадения по названию)."),
]
TerritoryRef = Annotated[
    str | None,
    Query(examples=["Мурманская область"],
          description="Территория: id (`r-93000000`) или название («Республика Тыва»). "
          "Включает вложенные территории."),
]  # fmt: skip


def _split(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [v.strip() for v in value.split(",") if v.strip()]


def create_app(source: DatabaseSource, mcp: bool = True) -> FastAPI:
    mcp_server = None
    if mcp:
        from .mcp_server import build_server

        mcp_server = build_server(source.get)

    @contextlib.asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        start = getattr(source, "start", None)
        if start:
            start()
        try:
            if mcp_server is not None:
                async with mcp_server.session_manager.run():
                    yield
            else:
                yield
        finally:
            stop = getattr(source, "stop", None)
            if stop:
                stop()

    app = FastAPI(
        title=API_TITLE,
        version=API_VERSION,
        description=API_DESCRIPTION,
        openapi_tags=TAGS,
        lifespan=lifespan,
        license_info={"name": "Данные: условия источников, см. ATTRIBUTION.md в выпуске"},
    )

    def db() -> q.Database:
        return source.get()

    @app.exception_handler(q.NotFound)
    async def not_found(_: Request, exc: q.NotFound) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "caveats": q.CAVEATS}, status_code=404)

    @app.exception_handler(q.BadRequest)
    async def bad_request(_: Request, exc: q.BadRequest) -> JSONResponse:
        return JSONResponse({"detail": str(exc), "caveats": q.CAVEATS}, status_code=400)

    def route(path: str, model: Any, tag: str, summary: str) -> Callable:
        return app.get(
            path,
            response_model=model,
            response_model_exclude_unset=True,
            tags=[tag],
            summary=summary,
            responses=ERRORS,
        )

    def root() -> dict:
        return {
            "name": API_TITLE,
            "docs": "/docs",
            "llms": "/llms.txt",
            "openapi": "/openapi.json",
            "api": "/v1",
            "mcp": "/mcp",
            "dataset_version": db().version,
        }

    # Pages, llms.txt and discovery documents; `/` still answers JSON on Accept: application/json.
    site.install(app, root)

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict:
        d = db()
        return {"ok": True, "dataset_version": d.version}

    @route("/v1/territories", m.Page[m.Territory], "territories", "Список территорий")
    def territories(
        kind: Annotated[
            str | None,
            Query(
                description="`country`, `federal_district`, `region`, `municipality`, `settlement`."
            ),
        ] = None,  # fmt: skip
        q_: Annotated[str | None, Query(alias="q", description="Часть названия.")] = None,
        parent: Annotated[str | None, Query(description="id родительской территории.")] = None,
        limit: Limit = q.DEFAULT_LIMIT,
        cursor: Cursor = None,
    ) -> dict:
        return q.list_territories(db(), kind, q_, parent, limit, cursor)

    @route("/v1/territories/{id}", m.TerritoryProfile, "territories", "Профиль территории")
    def territory(
        id: Annotated[
            str, PathParam(description="id территории или её название.", examples=["r-93000000"])
        ],
        include_candidates: Candidates = False,
        documents_limit: Annotated[int, Query(ge=0, le=200)] = 20,
    ) -> dict:
        """Программы X5 по данным Навигатора (есть и нет), документы, где названа
        территория или её города, сводка победивших заявок на гранты и последние значения
        показателей. Для городов и районов присутствие программ показано по их региону."""
        return q.get_territory(db(), id, include_candidates, documents_limit)

    @route("/v1/programs", m.Page[m.Program], "programs", "Список программ")
    def programs(
        kind: Annotated[str | None, Query(description="Вид программы.")] = None,
        q_: Annotated[str | None, Query(alias="q", description="Часть названия.")] = None,
        limit: Limit = q.DEFAULT_LIMIT,
        cursor: Cursor = None,
    ) -> dict:
        return q.list_programs(db(), kind, q_, limit, cursor)

    @route("/v1/programs/{id}", m.ProgramCoverage, "programs", "Охват программы")
    def program(
        id: Annotated[
            str, PathParam(description="id программы или её название.", examples=["foodsharing"])
        ],
        include_candidates: Candidates = False,
        documents_limit: Annotated[int, Query(ge=0, le=500)] = 50,
    ) -> dict:
        """Описание, названия в разных источниках, присутствие по регионам (Навигатор X5),
        документы с упоминанием программы, цифры из пресс-релизов и расхождения: регионы,
        где Навигатор показывает программу отсутствующей, а документы называют и программу,
        и регион."""
        return q.get_program_coverage(db(), id, include_candidates, documents_limit)

    @route("/v1/organizations", m.Page[m.Organization], "organizations", "Поиск организаций")
    def organizations(
        inn: Annotated[str | None, Query(description="ИНН.", examples=["9722063172"])] = None,
        q_: Annotated[str | None, Query(alias="q", description="Слова из названия.")] = None,
        topic: Annotated[
            str | None,
            Query(
                description="Слова из названий и направлений победивших заявок.",
                examples=["гуманитарной помощи"],
            ),
        ] = None,
        territory: TerritoryRef = None,
        limit: Limit = q.DEFAULT_LIMIT,
        cursor: Cursor = None,
    ) -> dict:
        """Организации с победившими заявками на президентские гранты: только у них в
        источниках есть ИНН. Разные ИНН никогда не объединяются."""
        return q.list_organizations(db(), inn, q_, topic, territory, limit, cursor)

    @route("/v1/organizations/{id}", m.OrganizationDetail, "organizations", "Организация")
    def organization(
        id: Annotated[
            str, PathParam(description="id (`inn-<ИНН>`) или ИНН.", examples=["9722063172"])
        ],
        include_candidates: Candidates = False,
    ) -> dict:
        """Победившие заявки, упоминания в документах и связи."""
        return q.get_organization(db(), id, include_candidates)

    @route("/v1/grants", m.Page[m.Grant], "grants", "Победившие заявки на гранты")
    def grants(
        territory: TerritoryRef = None,
        inn: Annotated[
            str | None, Query(description="ИНН организации.", examples=["9722063172"])
        ] = None,
        year: Annotated[int | None, Query(description="Год конкурса.")] = None,
        contest: Annotated[str | None, Query(description="Часть названия конкурса.")] = None,
        q_: Annotated[
            str | None,
            Query(alias="q", description="Слова из названия проекта или организации."),
        ] = None,
        direction: Annotated[str | None, Query(description="Часть названия направления.")] = None,
        limit: Limit = q.DEFAULT_LIMIT,
        cursor: Cursor = None,
    ) -> dict:
        """Только победившие заявки. Победа в конкурсе не означает, что проект выполнен."""
        return q.list_grants(db(), territory, inn, year, contest, q_, direction, limit, cursor)

    @route("/v1/documents", m.Page[m.Document], "documents", "Документы")
    def documents(
        program: Annotated[
            str | None, Query(description="id или название программы.", examples=["foodsharing"])
        ] = None,
        territory: TerritoryRef = None,
        kind: Annotated[str | None, Query(description="Вид документа (`doc_kind`).")] = None,
        from_: Annotated[
            str | None, Query(alias="from", description="Дата публикации не раньше, ГГГГ-ММ-ДД.")
        ] = None,
        to: Annotated[
            str | None, Query(description="Дата публикации не позже, ГГГГ-ММ-ДД.")
        ] = None,
        q_: Annotated[str | None, Query(alias="q", description="Слова из текста.")] = None,
        include_candidates: Candidates = False,
        limit: Limit = q.DEFAULT_LIMIT,
        cursor: Cursor = None,
    ) -> dict:
        return q.list_documents(
            db(), program, territory, kind, from_, to, q_, include_candidates, limit, cursor
        )

    @route("/v1/documents/{id}", m.DocumentDetail, "documents", "Документ")
    def document(
        id: Annotated[
            str,
            PathParam(
                description="id документа.",
                examples=["fund-news-vyruchaem-vmeste-28-30-maya-itogi"],
            ),
        ],
        include_candidates: Candidates = False,
    ) -> dict:
        """Текст, упоминания, связи (например, итоги акции и её анонс) и цифры из текста."""
        return q.get_document(db(), id, include_candidates)

    @route("/v1/indicators", m.Page[m.Indicator], "statistics", "Показатели")
    def indicators() -> dict:
        return q.list_indicators(db())

    @route("/v1/observations", m.Page[m.Observation], "statistics", "Значения показателей")
    def observations(
        indicator: Annotated[
            str | None, Query(description="id показателя.", examples=["poverty_share"])
        ] = None,
        territory: Annotated[
            str | None, Query(description="id или название территории (без вложенных).")
        ] = None,
        year: Annotated[int | None, Query(description="Год.")] = None,
        subject_type: Annotated[
            str | None, Query(description="`territory` или `document` (цифры из пресс-релизов).")
        ] = None,
        limit: Limit = q.DEFAULT_LIMIT,
        cursor: Cursor = None,
    ) -> dict:
        return q.list_observations(db(), indicator, territory, year, subject_type, limit, cursor)

    @route("/v1/compare/territories", m.Comparison, "territories", "Сравнение территорий")
    def compare(
        ids: Annotated[
            str,
            Query(
                description="Территории через запятую: id или названия, до 10.",
                examples=["Республика Тыва,Курская область,Рязанская область"],
            ),
        ],
        indicators: Annotated[
            str | None,
            Query(
                description="Показатели через запятую; по умолчанию население, бедность, "
                "медианный доход, безработица, доля старше трудоспособного возраста."
            ),
        ] = None,  # fmt: skip
        year: Annotated[
            int | None, Query(description="Год показателей; по умолчанию последний.")
        ] = None,
    ) -> dict:
        """Рядом: программы X5 (есть и нет по Навигатору), документы, победившие заявки и
        показатели."""
        return q.compare_territories(db(), _split(ids) or [], _split(indicators), year)

    @route("/v1/search", m.SearchResponse, "search", "Поиск")
    def search_route(
        q_: Annotated[
            str, Query(alias="q", description="Слова для поиска.", examples=["фудшеринг"])
        ],
        types: Annotated[
            str | None,
            Query(
                description="Типы через запятую: territory, program, organization, document, grant."
            ),
        ] = None,  # fmt: skip
        limit: Annotated[int, Query(ge=1, le=100)] = 10,
    ) -> dict:
        return q.search(db(), q_, _split(types), limit)

    @route("/v1/meta", m.Meta, "meta", "Версия данных и свежесть источников")
    def meta() -> dict:
        return q.sources_and_freshness(db())

    if mcp_server is not None:
        app.mount("/", mcp_server.streamable_http_app(
            streamable_http_path="/mcp", stateless_http=True, json_response=True,
            host="0.0.0.0",
        ))  # fmt: skip
    return app


class _NoDatabase:
    def get(self) -> q.Database:
        raise RuntimeError("no database: the app was built only for its OpenAPI document")


def openapi_document() -> dict:
    """The OpenAPI document, without a database."""
    return create_app(_NoDatabase(), mcp=False).openapi()


def write_openapi(path: Path) -> None:
    path.write_text(
        json.dumps(openapi_document(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
