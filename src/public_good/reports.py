"""CHANGES.md and ATTRIBUTION.md for a release. Both are user-facing and written in Russian
(master plan, section 8); data values stay as the sources publish them."""

from __future__ import annotations

import sqlite3
from collections import defaultdict
from pathlib import Path

SOURCE_LABELS = {
    "x5_navigator": "Навигатор Х5 (x5region.ru)",
    "x5_press": "Пресс-центр X5 (esg.x5.ru)",
    "fund": "Фонд «Выручаем» (выручаем.рф)",
    "tochno_catalog": "Если быть точным: каталог",
    "tochno_pres_grants": "Если быть точным: pres_grants",
    "tochno_regions_collection": "Если быть точным: regions_collection",
    "tochno_mun_demography": "Если быть точным: mun_demography",
    "tochno_settlements": "Если быть точным: settlements",
}
KIND_LABELS = {
    "x5_project": "страницы проектов",
    "x5_chip": "регионы на страницах проектов",
    "x5_shelf_item": "проекты «Большой полки»",
    "press_item": "пресс-релизы",
    "fund_news": "новости",
    "fund_direction": "направления",
    "fund_project": "проекты направлений",
    "grant_application": "заявки-победители",
    "rc_object": "территории",
    "rc_observation": "значения показателей",
    "mun_year": "муниципалитеты по годам",
    "settlement_row": "строки справочника населённых пунктов",
}
EXAMPLES = 10

Key = tuple[str, str, str]  # source_id, record_kind, natural_key


def _current(rows: list[tuple]) -> dict[Key, str]:
    return {(s, k, n): sha for s, k, n, sha in rows}


def previous_records(db_path: Path) -> dict[Key, str]:
    """Current records of a published database: the latest version of every key."""
    con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    rows = con.execute(
        """SELECT source_id, record_kind, natural_key, record_sha256 FROM (
             SELECT *, row_number() OVER (
               PARTITION BY source_id, record_kind, natural_key
               ORDER BY last_seen_at DESC, id DESC) AS version_rank
             FROM source_record)
           WHERE version_rank = 1 AND removed_at IS NULL"""
    ).fetchall()
    con.close()
    return _current(rows)


def _label(source_id: str, kind: str) -> str:
    return f"{SOURCE_LABELS.get(source_id, source_id)}, {KIND_LABELS.get(kind, kind)}"


def changes_md(version: str, current_rows: list[tuple], previous_db: Path | None) -> str:
    current = _current(current_rows)
    lines = [f"# Изменения в выпуске {version}", ""]
    if previous_db is None:
        lines += [
            "Первый выпуск: сравнивать не с чем. Ниже число записей по источникам.",
            "",
            "| Источник и тип записей | Записей |",
            "|---|---:|",
        ]
        totals: dict[tuple[str, str], int] = defaultdict(int)
        for source_id, kind, _ in current:
            totals[(source_id, kind)] += 1
        for (source_id, kind), n in sorted(totals.items()):
            count = f"{n:,}".replace(",", " ")
            lines.append(f"| {_label(source_id, kind)} | {count} |")
        return "\n".join(lines) + "\n"

    previous = previous_records(previous_db)
    groups: dict[tuple[str, str], dict[str, list[str]]] = defaultdict(
        lambda: {"added": [], "changed": [], "removed": []}
    )
    for key, sha in current.items():
        if key not in previous:
            groups[key[:2]]["added"].append(key[2])
        elif previous[key] != sha:
            groups[key[:2]]["changed"].append(key[2])
    for key in previous.keys() - current.keys():
        groups[key[:2]]["removed"].append(key[2])
    lines += ["Сравнение с предыдущим выпуском по естественным ключам записей.", ""]
    if not groups:
        lines.append("Изменений нет.")
        return "\n".join(lines) + "\n"
    lines += ["| Источник и тип записей | Добавлено | Изменено | Удалено |", "|---|---:|---:|---:|"]
    for (source_id, kind), g in sorted(groups.items()):
        lines.append(
            f"| {_label(source_id, kind)} | {len(g['added'])} | {len(g['changed'])} "
            f"| {len(g['removed'])} |"
        )
    words = {"added": "Добавлено", "changed": "Изменено", "removed": "Удалено"}
    for (source_id, kind), g in sorted(groups.items()):
        lines += ["", f"## {_label(source_id, kind)}"]
        for what, keys in g.items():
            if keys:
                shown = ", ".join(f"`{k}`" for k in sorted(keys)[:EXAMPLES])
                more = f" и ещё {len(keys) - EXAMPLES}" if len(keys) > EXAMPLES else ""
                lines.append(f"- {words[what]}: {shown}{more}")
    return "\n".join(lines) + "\n"


TOCHNO_DATASETS = {
    "tochno_pres_grants": "pres_grants",
    "tochno_regions_collection": "regions_collection",
    "tochno_mun_demography": "mun_demography",
    "tochno_settlements": "settlements",
}


def attribution_md(sources: list[dict[str, str]]) -> str:
    names = {s["id"]: s for s in sources}
    lines = [
        "# Источники и условия использования",
        "",
        "Набор данных собран из открытых публикаций X5, благотворительного фонда «Выручаем» "
        "и проекта «Если быть точным». Каждая запись хранит ссылку на страницу или файл, "
        "откуда она взята, и время загрузки.",
        "",
        "## Если быть точным (tochno.st)",
        "",
        "Наборы данных распространяются по лицензии Creative Commons BY 4.0 "
        "(https://creativecommons.org/licenses/by/4.0/deed.ru). При использовании нужно "
        "указать источник: «Если быть точным», название набора и ссылку на его страницу.",
        "",
        "| Набор | Страница | Лицензия |",
        "|---|---|---|",
    ]
    for sid, dataset in TOCHNO_DATASETS.items():
        lines.append(f"| {dataset} | {names[sid]['base_url']} | {names[sid]['license'] or '—'} |")
    lines += [
        "",
        "Из `pres_grants` взяты только заявки-победители и только структурные поля "
        "(без текстов заявок). Первичный источник данных о грантах: Фонд президентских "
        "грантов (президентскиегранты.рф). Статистика `regions_collection` и "
        "`mun_demography`: Росстат в обработке «Если быть точным».",
        "",
        "## Навигатор Х5 (x5region.ru)",
        "",
        "Подпись на сайте: «© ПАО «Корпоративный центр ИКС 5» Все права защищены». "
        "Отметки регионов, описания проектов и названия опубликованы так, как их показывает "
        "сайт, со ссылками на страницы.",
        "",
        "## Пресс-центр X5 (esg.x5.ru)",
        "",
        "Условия использования на сайте не указаны. Тексты пресс-релизов, ссылки на PDF и "
        "программные теги X5 опубликованы со ссылками на страницы.",
        "",
        "## Благотворительный фонд «Выручаем» (выручаем.рф)",
        "",
        "Подпись на сайте: «© 2026 Благотворительный фонд «Выручаем». Все права защищены». "
        "Новости и описания направлений опубликованы со ссылками на страницы.",
        "",
        "## Что добавлено при обработке",
        "",
        "- Связи между источниками (программы, упоминания территорий и организаций в "
        "текстах, пары «анонс — итоги») с указанием способа и уровня уверенности: "
        "`identifier`, `curated`, `unique_name`, `candidate`.",
        "- Цифры из пресс-релизов (тонны, килограммы, люди, магазины, регионы) с фрагментом "
        "текста, из которого они взяты.",
        "- Отсутствие записи не означает отсутствия деятельности. Заявка на грант не "
        "означает реализованного проекта.",
        "",
    ]
    return "\n".join(lines)
