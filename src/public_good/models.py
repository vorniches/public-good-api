"""Response models of the REST API. They document the JSON that queries.py returns.

Descriptions are in Russian (they become the OpenAPI document); field names in English.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Model(BaseModel):
    model_config = ConfigDict(extra="allow")


class Period(Model):
    """Период, который описывает запись."""

    start: str = Field(description="Начало периода, ISO 8601.")
    end: str = Field(description="Конец периода, ISO 8601.")


class Sourced(Model):
    """Происхождение записи: источник, точный адрес, период и время загрузки."""

    source_id: str | None = Field(None, description="Код источника, например `x5_navigator`.")
    source_name: str | None = Field(None, description="Название источника.")
    source_url: str | None = Field(
        None,
        description="Адрес записи у источника: страница новости или проекта; для наборов "
        "«Если быть точным» — страница набора данных.",
    )
    period: Period | None = Field(
        None, description="Период, который описывает запись; null, если периода нет."
    )
    fetched_at: str | None = Field(
        None, description="Когда сервис последний раз загрузил источник с этой записью (UTC)."
    )


CAVEATS_FIELD = Field(
    description="Две оговорки: отсутствие записи не означает отсутствия деятельности; "
    "заявка на грант не означает реализованный проект."
)


class Territory(Sourced):
    id: str = Field(description="`ru`, `fd-<slug>`, `r-<ОКТМО>`, `m-<ОКТМО>` или `s-<ОКТМО>`.")
    kind: Literal["country", "federal_district", "region", "municipality", "settlement"]
    name: str
    oktmo: str | None = None
    okato: str | None = None
    iso_3166_2: str | None = None
    parent_id: str | None = None
    lat: float | None = None
    lon: float | None = None


class TerritoryShort(Model):
    id: str
    kind: str
    name: str


class Program(Sourced):
    id: str
    name: str
    kind: str = Field(
        description="`program`, `campaign`, `contest`, `fund`, `fund_direction`, `x5_esg_program`."
    )
    url: str | None = None
    description_short: str | None = None
    owner_organization_id: str | None = None


class Claim(Sourced):
    """Утверждение источника: программа есть или нет в регионе в указанный период."""

    program_id: str
    program_name: str
    territory_id: str
    territory_name: str
    status: Literal["present", "absent"]
    evidence_kind: str = Field(description="`chip`: плашка региона на странице проекта.")


class MentionRef(Model):
    basis: str = Field(description="Как найдено упоминание: словарь, тег источника, шаблон.")
    confidence: Literal["identifier", "curated", "unique_name", "candidate"]
    snippet: str | None = None


class Document(Sourced):
    id: str
    title: str | None = None
    url: str
    published_at: str | None = None
    doc_kind: str = Field(
        description="`press_release`, `project_page`, `announcement`, `results`, "
        "`monthly_report`, `story`, `contest`, `event`, `other`."
    )
    pdf_url: str | None = None
    source_tag: str | None = Field(None, description="Собственный тег программы у источника.")
    mention: MentionRef | None = None
    mentions: list[Mention] | None = None
    excerpt: str | None = Field(None, description="Фрагмент текста с совпадением (поиск).")


class Mention(Model):
    """Документ упоминает программу, территорию или организацию."""

    document_id: str
    entity_type: Literal["program", "territory", "organization"]
    entity_id: str
    entity_name: str | None = None
    basis: str = Field(description="Метод: `dictionary`, `source_tag`, `region_pattern`, ...")
    confidence: Literal["identifier", "curated", "unique_name", "candidate"]
    snippet: str | None = None
    document: Document | None = None


class DocumentFull(Document):
    text: str | None = None


class OrganizationRef(Model):
    id: str | None = None
    inn: str | None = None
    name: str | None = None


class TerritoryRef(Model):
    id: str | None = None
    name: str | None = None


class Grant(Sourced):
    """Победившая заявка Фонда президентских грантов. Не означает реализованный проект."""

    req_num: str
    contest: str | None = None
    year: int | None = None
    organization: OrganizationRef
    territory: TerritoryRef
    direction: str | None = None
    project_title: str | None = None
    date_req: str | None = None
    implem_start: str | None = None
    implem_end: str | None = None
    money_req_grant: float | None = None
    cofunding: float | None = None
    total_money: float | None = None
    winner: bool
    pj_geo_raw: str | None = Field(None, description="География проекта, как в заявке.")
    link: str | None = Field(None, description="Страница заявки на сайте фонда.")


class Organization(Sourced):
    id: str
    inn: str | None = None
    ogrn: str | None = None
    ogrn_variants: int | None = None
    name: str
    winning_applications: int | None = Field(
        None, description="Число победивших заявок (с учётом фильтров запроса)."
    )


class Observation(Sourced):
    indicator_id: str
    indicator_name: str
    unit: str | None = None
    subject_type: str
    subject_id: str
    breakdown: str
    value: float | None = None
    value_text: str | None = None
    method: str | None = Field(None, description="`regex` для цифр из пресс-релизов.")
    snippet: str | None = Field(None, description="Предложение, из которого взята цифра.")


class Link(Sourced):
    entity_a_type: str
    entity_a_id: str
    entity_b_type: str
    entity_b_id: str
    link_type: str = Field(description="`results_of`, `grant_for`, ...")
    basis: str
    confidence: Literal["identifier", "curated", "unique_name", "candidate"]
    evidence: str | None = None


class Indicator(Sourced):
    id: str
    name: str
    unit: str | None = None
    source_indicator_code: str | None = None
    methodology_url: str | None = None
    observations: int
    subject_types: list[str]


class Page[T](Model):
    total: int = Field(description="Сколько записей подходит под запрос.")
    items: list[T]
    next_cursor: str | None = Field(
        None, description="Передайте в `cursor`, чтобы получить следующую страницу."
    )
    note: str | None = None
    caveats: list[str] = CAVEATS_FIELD


class PresenceBlock(Model):
    present: list[Claim]
    absent: list[Claim]
    basis: str


class DocumentBlock(Model):
    total: int
    by_source: dict[str, int] | None = None
    items: list[Document]


class YearSummary(Model):
    year: int
    winning_applications: int
    organizations: int
    money_req_grant_sum: float | None = None


class GrantSummary(Model):
    winning_applications: int
    organizations: int
    money_req_grant_sum: float | None = None
    years: Period | None = None
    by_year: list[YearSummary]
    basis: str


class TerritoryProfile(Model):
    territory: Territory
    parent: TerritoryShort | None = None
    children: dict[str, int]
    programs: PresenceBlock
    documents: DocumentBlock
    grants: GrantSummary | None = None
    indicators: list[Observation]
    notes: list[str]
    caveats: list[str] = CAVEATS_FIELD


class Alias(Model):
    alias: str
    source_id: str
    source_name: str | None = None
    source_ref: str | None = None
    url: str | None = None


class Relation(Model):
    id: str
    name: str
    relation: str
    basis: str | None = Field(None, description="`source_page` или `judgement`.")


class ProgramDetail(Program):
    aliases: list[Alias]
    parents: list[Relation]
    children: list[Relation]


class DisagreementDocument(Model):
    id: str
    title: str | None = None
    url: str
    published_at: str | None = None


class Disagreement(Model):
    territory_id: str
    territory_name: str
    claim: Claim
    documents: list[DisagreementDocument]
    note: str


class ProgramCoverage(Model):
    program: ProgramDetail
    presence: PresenceBlock
    documents: DocumentBlock
    reported_figures: list[Observation]
    disagreements: list[Disagreement]
    links: list[Link]
    note: str | None = None
    caveats: list[str] = CAVEATS_FIELD


class OrganizationName(Model):
    name: str
    source_id: str | None = None


class GrantBlock(Model):
    total: int
    items: list[Grant]


class OrganizationDetail(Model):
    organization: Organization
    names: list[OrganizationName]
    grants: GrantBlock
    mentions: list[Mention]
    links: list[Link]
    candidates_hidden: int | None = None
    note: str | None = None
    caveats: list[str] = CAVEATS_FIELD


class DocumentDetail(Model):
    document: DocumentFull
    mentions: list[Mention]
    links: list[Link]
    reported_figures: list[Observation]
    caveats: list[str] = CAVEATS_FIELD


class ProgramShort(Model):
    id: str
    name: str


class ComparedPrograms(Model):
    present: list[ProgramShort]
    absent: list[ProgramShort]
    claims: list[Claim]


class ComparedTerritory(Model):
    territory: Territory
    programs: ComparedPrograms
    documents: DocumentBlock
    grants: GrantSummary | None = None
    indicators: list[Observation]


class Comparison(Model):
    indicators: list[str]
    year: int | None = None
    territories: list[ComparedTerritory]
    caveats: list[str] = CAVEATS_FIELD


class SearchResults(Model):
    territory: list[Territory] | None = None
    program: list[Program] | None = None
    organization: list[Organization] | None = None
    document: list[Document] | None = None
    grant: list[Grant] | None = None


class SearchResponse(Model):
    query: str
    results: SearchResults
    note: str | None = None
    caveats: list[str] = CAVEATS_FIELD


class SourceState(Model):
    id: str
    name: str
    url: str
    license: str | None = None
    last_fetch_at: str | None = None
    last_success_at: str | None = None
    stale: bool | None = Field(
        None, description="true: последняя загрузка не удалась, данные — с прошлой успешной."
    )


class Meta(Model):
    dataset_version: str | None = Field(None, description="Версия данных, дата сборки.")
    schema_version: str
    built_at: str | None = None
    content_sha256: str | None = None
    sources: list[SourceState]
    row_counts: dict[str, int] | None = None
    downloads: dict[str, str | None]
    caveats: list[str] = CAVEATS_FIELD


class Error(Model):
    detail: str
    caveats: list[str] = CAVEATS_FIELD


Document.model_rebuild()
