"""MCP server (master plan, phase 6): the queries of queries.py as tools for agents.

Mounted in the REST app over streamable HTTP at /mcp, or run over stdio against a local
file: `uv run public-good mcp --db path/to/public-good.sqlite`. Tool descriptions are in
Russian and state the two caveats agents most often get wrong.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from . import queries as q

CAVEAT_TEXT = (
    "Важно: (1) отсутствие записи не означает отсутствия деятельности — только то, что в "
    "источниках сервиса сведений не найдено; (2) заявка на грант, даже победившая, не "
    "означает реализованный проект — источник не публикует отчёты о выполнении. "
    "У каждой записи есть источник (source_name, source_url), период (period) и время "
    "загрузки (fetched_at); у связей — basis и confidence."
)

INSTRUCTIONS = (
    "Открытая база об общественно полезных инициативах в России: программы X5 (Навигатор X5 "
    "и пресс-центр), фонд «Выручаем», наборы «Если быть точным» (президентские гранты, "
    "региональная статистика, муниципальная демография). База хранит утверждения источников "
    "с происхождением; если источники расходятся, показаны обе версии. "
    + CAVEAT_TEXT
    + " Начните с search, если не знаете id; территории и программы можно передавать по "
    "названию."
)

READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)


def _answer(fn: Callable[..., dict[str, Any]], *args: Any) -> dict[str, Any]:
    """Run a query; "no record found" and bad arguments reach the agent as tool errors."""
    try:
        return fn(*args)
    except (q.NotFound, q.BadRequest) as exc:
        raise ToolError(str(exc)) from exc


def _describe(text: str) -> str:
    return f"{text}\n\n{CAVEAT_TEXT}"


def build_server(get_db: Callable[[], q.Database], name: str = "public-good") -> MCPServer:
    server = MCPServer(name=name, instructions=INSTRUCTIONS, version="1.0.0", log_level="WARNING")

    def tool(description: str):
        return server.tool(description=_describe(description), annotations=READ_ONLY)

    @tool(
        "Поиск по базе: территории (по названию), программы, организации (по названию), "
        "документы (полнотекстовый поиск по пресс-релизам X5, новостям фонда и страницам "
        "проектов) и победившие заявки на гранты (по названию проекта). Слова ищутся по "
        "началу, все слова обязательны."
    )
    def search(
        query: Annotated[str, Field(description="Слова для поиска, например «фудшеринг».")],
        entity_types: Annotated[
            list[str] | None,
            Field(
                description="Типы: territory, program, organization, document, grant. "
                "По умолчанию все."
            ),
        ] = None,  # fmt: skip
        limit: Annotated[int, Field(ge=1, le=100, description="Результатов на тип.")] = 10,
    ) -> dict[str, Any]:
        return _answer(q.search, get_db(), query, entity_types, limit)

    @tool(
        "Профиль территории (страна, федеральный округ, регион, муниципалитет, населённый "
        "пункт): какие программы X5 есть и каких нет по данным Навигатора X5 (2025, по "
        "регионам), документы, где названа территория или её города, сводка победивших "
        "заявок на президентские гранты по годам и последние значения показателей "
        "(бедность, доходы, население и др.)."
    )
    def get_territory_profile(
        territory: Annotated[
            str, Field(description="id (`r-93000000`) или название («Республика Тыва»).")
        ],
        include_candidates: Annotated[
            bool, Field(description="Показать и слабые совпадения (`candidate`).")
        ] = False,
    ) -> dict[str, Any]:
        return _answer(q.get_territory, get_db(), territory, include_candidates)

    @tool(
        "Охват программы: где она есть и где её нет по Навигатору X5 (с источником каждой "
        "записи), документы с упоминанием программы (пресс-релизы X5, новости фонда), цифры "
        "из пресс-релизов с предложением-источником и явные расхождения: регионы, где "
        "Навигатор показывает программу отсутствующей, а документы называют и программу, и "
        "регион. Сервис не выбирает, какой источник прав."
    )
    def get_program_coverage(
        program: Annotated[
            str, Field(description="id (`foodsharing`) или название («Фудшеринг»).")
        ],
        include_candidates: Annotated[
            bool, Field(description="Показать и слабые совпадения (`candidate`).")
        ] = False,
    ) -> dict[str, Any]:
        return _answer(q.get_program_coverage, get_db(), program, include_candidates)

    @tool(
        "Найти организации. Организации с ИНН в базе — только те, у кого есть победившие "
        "заявки на президентские гранты; разные ИНН никогда не объединяются. topic ищет "
        "слова в названиях и направлениях их победивших заявок, territory оставляет тех, у "
        "кого есть победившая заявка в этой территории, name ищет по названию."
    )
    def find_organizations(
        topic: Annotated[
            str | None, Field(description="Слова темы, например «гуманитарной помощи».")
        ] = None,
        territory: Annotated[str | None, Field(description="id или название территории.")] = None,
        name: Annotated[str | None, Field(description="Слова из названия организации.")] = None,
        inn: Annotated[str | None, Field(description="ИНН.")] = None,
        limit: Annotated[int, Field(ge=1, le=q.MAX_LIMIT)] = 20,
        cursor: Annotated[str | None, Field(description="next_cursor из прошлого ответа.")] = None,
    ) -> dict[str, Any]:
        return _answer(q.list_organizations, get_db(), inn, name, topic, territory, limit, cursor)

    @tool(
        "Победившие заявки Фонда президентских грантов (набор «Если быть точным», без "
        "проигравших заявок и без текстов заявок). Территория заявки — регион организации."
    )
    def list_grants(
        territory: Annotated[str | None, Field(description="id или название территории.")] = None,
        inn: Annotated[str | None, Field(description="ИНН организации.")] = None,
        year: Annotated[int | None, Field(description="Год конкурса.")] = None,
        contest: Annotated[str | None, Field(description="Часть названия конкурса.")] = None,
        query: Annotated[
            str | None, Field(description="Слова из названия проекта или организации.")
        ] = None,
        direction: Annotated[str | None, Field(description="Часть названия направления.")] = None,
        limit: Annotated[int, Field(ge=1, le=q.MAX_LIMIT)] = 20,
        cursor: Annotated[str | None, Field(description="next_cursor из прошлого ответа.")] = None,
    ) -> dict[str, Any]:
        return _answer(
            q.list_grants, get_db(), territory, inn, year, contest, query, direction, limit, cursor
        )

    @tool(
        "Сравнить до 10 территорий рядом: программы X5 (есть и нет по Навигатору), "
        "документы, победившие заявки на гранты и показатели за последний или указанный год."
    )
    def compare_territories(
        territories: Annotated[
            list[str],
            Field(description='id или названия, например ["Республика Тыва", "Курская область"].'),
        ],  # fmt: skip
        indicators: Annotated[
            list[str] | None,
            Field(
                description="id показателей; по умолчанию население, бедность, медианный "
                "доход, безработица, доля старше трудоспособного возраста."
            ),
        ] = None,  # fmt: skip
        year: Annotated[int | None, Field(description="Год показателей.")] = None,
    ) -> dict[str, Any]:
        return _answer(q.compare_territories, get_db(), territories, indicators, year)

    @tool(
        "Документ целиком: текст пресс-релиза X5, новости фонда или страницы проекта, "
        "упоминания программ, территорий и организаций (с методом и уровнем уверенности), "
        "связи (например, итоги акции и её анонс) и цифры из текста."
    )
    def get_document(
        id: Annotated[str, Field(description="id документа, например `x5-press-102`.")],
        include_candidates: Annotated[
            bool, Field(description="Показать и слабые совпадения (`candidate`).")
        ] = False,
    ) -> dict[str, Any]:
        return _answer(q.get_document, get_db(), id, include_candidates)

    @tool(
        "Источники и свежесть данных: версия набора, когда каждый источник загружался в "
        "последний раз и успешно, устарел ли он, ссылки на полный дамп."
    )
    def get_sources_and_freshness() -> dict[str, Any]:
        return _answer(q.sources_and_freshness, get_db())

    return server
