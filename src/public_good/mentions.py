"""Mentions: documents -> programs, territories and organizations (master plan, section 5).

Every mention stores its method, confidence and the snippet it came from. A mention is never
a presence claim: it says only that the text names the entity.

Programs
  - `dictionary` (unique_name): an alias from curated/program_crosswalk.csv;
  - `source_tag` (identifier): the press center's own program tag;
  - `source_page` (identifier): an X5 Navigator project page and its own program.
Territories
  - `region_pattern` (unique_name): inflected region names and the curated short forms;
  - `town_pattern` (unique_name): a town from `settlements` whose name is unique in Russia,
    or whose region the same document names. Ambiguous names stay unresolved.
Organizations
  - `fund_name` (identifier): the fund «Выручаем», whose INN is published in its report;
  - `quoted_name`: a quoted name after an organization word (фонд, БФ, АНО, НКО,
    организация, ассоциация, движение, союз, отряд, банк еды: «фонд «Хорошие истории»»),
    matched against the quoted part of organization names in `pres_grants`. One INN gives
    `unique_name` when the name is seen in texts of both X5 and the fund, `candidate` when
    only one of them names it (weak evidence); several INNs give `candidate` rows for each.
    Names are never used to merge organizations.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from .patterns import (
    AFTER,
    BEFORE,
    compile_any,
    find_all,
    inflect_name,
    region_name_pattern,
    snippet,
    star_pattern,
)
from .programs import CrosswalkRow

STOPLIST_FILE = Path("curated") / "mention_stoplist.txt"
TERRITORY_PATTERNS_FILE = Path("curated") / "territory_patterns.csv"

FUND_INN = "9722063172"
FUND_ORG_ID = f"inn-{FUND_INN}"
MAX_CANDIDATES = 10

# Which owner a document source belongs to, for the corroboration rule.
OWNER = {"x5_press": "x5", "x5_navigator": "x5", "fund": "fund"}


@dataclass(frozen=True)
class Doc:
    id: str
    source_id: str
    text: str  # title, a blank line, then the body
    tag_slug: str | None = None
    page_program: str | None = None  # X5 project page: its program id


@dataclass(frozen=True)
class Mention:
    document_id: str
    entity_type: str
    entity_id: str
    method: str
    confidence: str
    snippet: str
    start: int = 0
    matched: str = ""


@dataclass
class Stoplist:
    """curated/mention_stoplist.txt. Entry types:

    - `town: <name>`: a town from `settlements` that is never matched, in any form;
    - `territory: <text>`: an exact matched text that is never a territory mention;
    - `organization: <name>`: a quoted name that is never an organization mention.
    """

    entries: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))

    def blocks(self, entry_type: str, text: str) -> bool:
        return _norm(text) in self.entries.get(entry_type, ())


def _norm(value: str) -> str:
    value = re.sub(r"[«»\"“”„‘’']", "", value)
    return " ".join(value.lower().replace("ё", "е").split())


STOP_TYPES = ("town", "territory", "organization")


def load_stoplist(path: Path = STOPLIST_FILE) -> Stoplist:
    stop = Stoplist()
    for line_no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        kind, sep, text = line.partition(":")
        if not sep or kind.strip() not in STOP_TYPES or not text.strip():
            raise ValueError(f"{path}:{line_no}: expected '<{'|'.join(STOP_TYPES)}>: <text>'")
        stop.entries[kind.strip()].add(_norm(text))
    return stop


def _dedupe(mentions: list[Mention]) -> list[Mention]:
    """One row per (document, entity, method): the first occurrence in the text."""
    best: dict[tuple[str, str, str, str], Mention] = {}
    for m in sorted(mentions, key=lambda m: (m.start, m.entity_id)):
        key = (m.document_id, m.entity_type, m.entity_id, m.method)
        best.setdefault(key, m)
    return sorted(best.values(), key=lambda m: (m.document_id, m.entity_type, m.entity_id))


# Programs ------------------------------------------------------------------------------


class ProgramMatcher:
    def __init__(self, programs: list[CrosswalkRow]) -> None:
        self.by_pattern: list[tuple[re.Pattern[str], str]] = []
        for p in programs:
            for alias in p.aliases:
                regex = re.compile(BEFORE + "(?:" + star_pattern(alias) + ")" + AFTER)
                self.by_pattern.append((regex, p.program_id))
        self.by_tag = {
            ref.key: p.program_id for p in programs for ref in p.refs if ref.kind == "x5_press_tag"
        }

    def mentions(self, doc: Doc) -> list[Mention]:
        out = []
        for regex, program_id in self.by_pattern:
            for hit in find_all(regex, doc.text):
                out.append(
                    Mention(
                        doc.id, "program", program_id, "dictionary", "unique_name",
                        snippet(doc.text, hit.start, hit.end), hit.start, hit.text,
                    )
                )  # fmt: skip
        if doc.tag_slug and doc.tag_slug in self.by_tag:
            out.append(
                Mention(doc.id, "program", self.by_tag[doc.tag_slug], "source_tag", "identifier",
                        f"program tag: {doc.tag_slug}", -1, doc.tag_slug)
            )  # fmt: skip
        if doc.page_program:
            out.append(
                Mention(doc.id, "program", doc.page_program, "source_page", "identifier",
                        "the program's own page", -1, "")
            )  # fmt: skip
        return out


# Territories ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Town:
    territory_id: str
    name: str
    region_id: str


class TerritoryMatcher:
    """Regions by inflected names and curated short forms; towns from `settlements`."""

    def __init__(
        self,
        region_names: list[tuple[str, str]],
        short_forms: list[tuple[str, str]],
        towns: list[Town],
        stoplist: Stoplist,
    ) -> None:
        """region_names: (territory id, name) for every region-level name and alias;
        short_forms: (territory id, `*` pattern); towns: towns with their region."""
        self.stoplist = stoplist
        patterns: dict[str, set[str]] = defaultdict(set)
        for tid, name in region_names:
            regex = region_name_pattern(name)
            if regex:
                patterns[regex].add(tid)
        for tid, form in short_forms:
            patterns[star_pattern(form, free_first_letter=False)].add(tid)
        clashes = {p: ids for p, ids in patterns.items() if len(ids) > 1}
        if clashes:
            raise ValueError(f"region patterns map to several territories: {clashes}")
        self.regions = [
            (re.compile(BEFORE + "(?:" + p + ")" + AFTER), next(iter(ids)))
            for p, ids in sorted(patterns.items())
        ]
        region_level = {_norm(name) for _, name in region_names}
        self.towns: dict[str, list[Town]] = defaultdict(list)
        self.town_regex: dict[str, re.Pattern[str]] = {}
        for town in towns:
            if _norm(town.name) in region_level:
                continue  # Москва, Санкт-Петербург, Севастополь are regions
            self.towns[town.name].append(town)
            if town.name not in self.town_regex:
                self.town_regex[town.name] = re.compile(inflect_name(town.name))
        self.any_town = compile_any([r.pattern for r in self.town_regex.values()])
        self.first_letters: dict[str, list[str]] = defaultdict(list)
        for name in self.town_regex:
            self.first_letters[name[:2]].append(name)
        self.unresolved: list[tuple[str, str]] = []

    def _town_names(self, matched: str) -> list[str]:
        return [
            name
            for name in self.first_letters.get(matched[:2], [])
            if self.town_regex[name].fullmatch(matched)
        ]

    def mentions(self, doc: Doc) -> list[Mention]:
        out = []
        spans = []
        for regex, tid in self.regions:
            for hit in find_all(regex, doc.text):
                spans.append((hit.start, hit.end))
                if self.stoplist.blocks("territory", hit.text):
                    continue
                out.append(
                    Mention(doc.id, "territory", tid, "region_pattern", "unique_name",
                            snippet(doc.text, hit.start, hit.end), hit.start, hit.text)
                )  # fmt: skip
        named_regions = {m.entity_id for m in out}
        for hit in find_all(self.any_town, doc.text):
            if any(a < hit.end and hit.start < b for a, b in spans):
                continue  # part of a region name: «в Ханты-Мансийском автономном округе»
            if _DISTRICT_AFTER.match(doc.text, hit.end):
                continue  # an adjective of a district: «в Красноярском крае», «Сурском районе»
            if self.stoplist.blocks("territory", hit.text):
                continue
            names = [n for n in self._town_names(hit.text) if not self.stoplist.blocks("town", n)]
            candidates = [t for name in names for t in self.towns[name]]
            if not candidates:
                continue
            if len(candidates) > 1:
                candidates = [t for t in candidates if t.region_id in named_regions]
            if len(candidates) != 1:
                self.unresolved.append((doc.id, hit.text))
                continue
            town = candidates[0]
            out.append(
                Mention(doc.id, "territory", town.territory_id, "town_pattern", "unique_name",
                        snippet(doc.text, hit.start, hit.end), hit.start, hit.text)
            )  # fmt: skip
        return out


_DISTRICT_AFTER = re.compile(
    r"\s+(?:кра[йяюе]|район|округ|област|муниципальн|городск|сельск|поселени)"
)


# Organizations -------------------------------------------------------------------------

_ORG_WORD = re.compile(
    BEFORE + r"(?:[Фф]онд[а-я]{0,3}|БФ|АНО|НКО|[Оо]рганизаци[а-я]{0,3}|[Аа]ссоциаци[а-я]{0,3}"
    r"|[Дд]вижени[а-я]{0,3}|[Сс]оюз[а-я]{0,3}|[Оо]тряд[а-я]{0,3}|(?P<bank>[Бб]анк[а-я]{0,3} еды))"
    + AFTER
)
_QUOTE_OPEN = "«"
_FUND_NAME = re.compile(r"«Выручаем»")


def quoted_after(text: str, pos: int, max_gap: int = 25) -> list[tuple[int, int, str]]:
    """Quoted names that follow position `pos`: «A», «B» и «C». Nested quotes kept inside."""
    found = []
    i = pos
    gap = text[i : i + max_gap]
    first = gap.find(_QUOTE_OPEN)
    if first == -1 or re.search(r"[.!?\n]", gap[:first]):
        return found
    i += first
    while i < len(text) and text[i] == _QUOTE_OPEN:
        depth, j = 0, i
        while j < len(text):
            if text[j] == "«":
                depth += 1
            elif text[j] == "»":
                depth -= 1
                if depth == 0:
                    break
            elif text[j] == "\n":
                break
            j += 1
        if depth != 0:
            break
        found.append((i, j + 1, text[i + 1 : j]))
        rest = re.match(r"\s*(?:,|и|,\s*а также)\s*", text[j + 1 :])
        if not rest:
            break
        i = j + 1 + rest.end()
    return found


def core_name(org_name: str) -> str | None:
    """Quoted part of a registered name: 'БЛАГОТВОРИТЕЛЬНЫЙ ФОНД "ХОРОШИЕ ИСТОРИИ"' ->
    'хорошие истории'; None when the name has no quoted part."""
    m = re.search(r"[\"«“„]", org_name)
    if m is None:
        return None
    core = _norm(org_name[m.start() :])
    return core if len(core) >= 3 else None


class OrganizationMatcher:
    def __init__(self, names: list[tuple[str, str]], stoplist: Stoplist, skip: set[str]) -> None:
        """names: (organization id, registered name); skip: normalized names that are
        programs or brands handled elsewhere."""
        self.stoplist = stoplist
        self.skip = skip
        self.index: dict[str, set[str]] = defaultdict(set)
        for org_id, name in names:
            core = core_name(name)
            if core:
                self.index[core].add(org_id)

    def raw_mentions(self, doc: Doc) -> list[tuple[Mention, int]]:
        """Mentions with the number of candidate INNs; confidence is set later."""
        out: list[tuple[Mention, int]] = []
        for m in _FUND_NAME.finditer(doc.text):
            out.append(
                (Mention(doc.id, "organization", FUND_ORG_ID, "fund_name", "identifier",
                         snippet(doc.text, m.start(), m.end()), m.start(), m.group(0)), 1)
            )  # fmt: skip
        for word in _ORG_WORD.finditer(doc.text):
            for start, end, name in quoted_after(doc.text, word.end()):
                key = _norm(name)
                if word.group("bank") and not key.startswith("банк еды"):
                    key = "банк еды " + key  # «Банк еды «Русь»» is the name «Банк еды Русь»
                if (
                    key in self.skip
                    or key == "выручаем"
                    or self.stoplist.blocks("organization", name)
                ):
                    continue
                orgs = sorted(self.index.get(key, ()))
                if not orgs or len(orgs) > MAX_CANDIDATES:
                    continue
                for org_id in orgs:
                    out.append(
                        (Mention(doc.id, "organization", org_id, "quoted_name", "candidate",
                                 snippet(doc.text, start, end), start, name), len(orgs))
                    )  # fmt: skip
        return out


def organization_mentions(matcher: OrganizationMatcher, docs: list[Doc]) -> list[Mention]:
    raw = [(m, n, doc.source_id) for doc in docs for m, n in matcher.raw_mentions(doc)]
    owners: dict[str, set[str]] = defaultdict(set)
    for m, n, source_id in raw:
        if m.method == "quoted_name" and n == 1:
            owners[m.entity_id].add(OWNER.get(source_id, source_id))
    out = []
    for m, n, _ in raw:
        if m.method == "quoted_name" and n == 1 and len(owners[m.entity_id]) >= 2:
            m = Mention(m.document_id, m.entity_type, m.entity_id, m.method, "unique_name",
                        m.snippet, m.start, m.matched)  # fmt: skip
        out.append(m)
    return out


# All together --------------------------------------------------------------------------


@dataclass
class MentionResult:
    mentions: list[Mention]
    unresolved_towns: list[tuple[str, str]]


def find_mentions(
    docs: list[Doc],
    programs: ProgramMatcher,
    territories: TerritoryMatcher,
    organizations: OrganizationMatcher,
) -> MentionResult:
    found: list[Mention] = []
    for doc in docs:
        found += programs.mentions(doc)
        found += territories.mentions(doc)
    found += organization_mentions(organizations, docs)
    return MentionResult(_dedupe(found), sorted(set(territories.unresolved)))
