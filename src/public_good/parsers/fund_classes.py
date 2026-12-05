"""Classification of fund news by rules on slug, title, page type and text.

Classes: announcement, results, monthly_report, story (stories and feedback), contest,
event, other. The first matching rule wins; the rule name is stored with the class so a
reviewer can see why an item got its class. Rules on the slug and title come first; rules
on the opening of the text only apply to items no other rule matched.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

DOC_KINDS = ("announcement", "results", "monthly_report", "story", "contest", "event", "other")

# Number of characters at the start of the text that the text rules look at.
OPENING = 300


@dataclass(frozen=True)
class NewsFacts:
    slug: str
    title: str
    page_type: str  # the site's own label: 'Новость' or 'Событие'
    text: str


@dataclass(frozen=True)
class Rule:
    name: str
    doc_kind: str
    test: Callable[[NewsFacts], bool]


def _slug(pattern: str) -> Callable[[NewsFacts], bool]:
    rx = re.compile(pattern)
    return lambda n: bool(rx.search(n.slug.lower()))


def _title(pattern: str) -> Callable[[NewsFacts], bool]:
    rx = re.compile(pattern, re.IGNORECASE)
    return lambda n: bool(rx.search(n.title))


def _opening(pattern: str) -> Callable[[NewsFacts], bool]:
    rx = re.compile(pattern, re.IGNORECASE)
    return lambda n: bool(rx.search(n.text[:OPENING]))


_MONTHS = "января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря"
# Transliterated month stems as they appear in slugs: '28-30-maya', '23-25-july'.
_SLUG_MONTHS = (
    r"(?:yanv|janv|fevr|mart|apr|ma[ijy]|i?jun|iyun|iun|i?jul|iyul|iul|"
    r"avg|aug|sent|okt|no[jy]a|dek)"
)

_INVITATION = (
    r"присоединяйтесь|приглашаем|приходите|подарите|помогите|поможем|давайте|"
    r"запускае[тм]|запустит|пройдет|стартует|проводят|проводит|продлеваем|собираем|"
    r"округляйте|разыгрываем"
)
_OUTCOME = (
    r"\b(собрали|собрала|помогли|передали|передала|получили|накормили|выручили|"
    r"направила|отгрузил|увеличила|вернулись)\b"
)

RULES: tuple[Rule, ...] = (
    # Monthly (and the one quarterly) reports: slugs otchet-<month>, otchet-za-<month>.
    Rule("slug_otchet", "monthly_report", _slug(r"^otchet-")),
    # Grant contests run by the fund, contests and awards it took part in.
    Rule("slug_contest", "contest", _slug(r"konkurs|grant|sosed")),
    Rule("title_contest", "contest", _title(r"конкурс|грант")),
    # The site's own label for campaign pages with a place and a date range.
    Rule("page_type_event", "event", lambda n: n.page_type == "Событие"),
    # Feedback from people who got help, and personal stories.
    Rule("slug_feedback", "story", _slug(r"otzyv|spasibo-fondu|istori")),
    # Results of campaigns and of the year.
    Rule("slug_results", "results", _slug(r"itogi|otchyot|otchjot|^report\d{4}$|godovoj-otchet")),
    Rule("title_results", "results", _title(r"\bитог")),
    # Announcements: date ranges in the slug or title, invitations, launches.
    Rule("slug_dates", "announcement", _slug(rf"\d{{1,2}}-\d{{1,2}}-{_SLUG_MONTHS}|anons|start")),
    Rule(
        "title_dates",
        "announcement",
        _title(rf"\d{{1,2}}\s*(?:[–—-]|и|по)\s*\d{{1,2}}\s+(?:{_MONTHS})"),
    ),
    Rule("title_invitation", "announcement", _title(_INVITATION)),
    # Titles that report an outcome in the past tense.
    Rule("title_outcome", "results", _title(_OUTCOME)),
    # The opening of the text, for items the slug and title do not settle.
    Rule("text_invitation", "announcement", _opening(_INVITATION)),
    Rule("text_outcome", "results", _opening(_OUTCOME + r"|\bитог")),
)


def classify(news: NewsFacts) -> tuple[str, str]:
    """(doc_kind, rule name) for one news item."""
    for rule in RULES:
        if rule.test(news):
            return rule.doc_kind, rule.name
    return "other", "no_rule"
