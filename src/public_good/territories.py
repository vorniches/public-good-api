"""Reference spine: territories and the resolution of region names.

Territory ids:
- 'ru' for the country;
- 'fd-<slug>' for federal districts ('fd-tsentralnyy');
- 'r-<OKTMO>' for regions; the composite statistical regions (Архангельская and Тюменская
  области with their autonomous okrugs) are 'r-<OKTMO>-with-okrugs', while 'r-<OKTMO>' is
  the region without them;
- 'm-<OKTMO>' for municipalities (mun_demography);
- 's-<OKTMO>' for settlements, 's-<OKTMO>-<slug of name>' when one OKTMO carries several
  named settlements.

Name resolution (master plan, section 5) is an exact match after normalization (case, «ё»,
dashes, spaces), first against curated/territory_aliases.csv, then against the canonical
names of regions, federal districts and the country. Nothing fuzzy: an unknown spelling is
an error until a row is added to the alias file.
"""

from __future__ import annotations

import csv
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

from .text import slugify

ALIAS_FILE = Path("curated") / "territory_aliases.csv"
ALIAS_COLUMNS = ["alias", "oktmo", "variant", "source", "note"]
VARIANTS = {"": "", "with_okrugs": "-with-okrugs"}

_DASHES = re.compile(r"\s*[‐‑‒–—―−-]\s*")


def normalize_name(name: str) -> str:
    """Case, «ё»/«е», every dash and the spaces around it, runs of spaces."""
    value = name.replace(" ", " ").lower().replace("ё", "е")
    value = _DASHES.sub("-", value)
    return " ".join(value.split())


class UnresolvedNames(Exception):
    def __init__(self, names: list[tuple[str, str]]) -> None:
        self.names = sorted(set(names))
        listing = "\n".join(f"  {source}: {name!r}" for source, name in self.names)
        super().__init__(
            f"{len(self.names)} territory name(s) do not resolve; add rows to "
            f"{ALIAS_FILE} (alias, oktmo, variant, source, note):\n{listing}"
        )


@dataclass(frozen=True)
class AliasRow:
    alias: str
    oktmo: str
    variant: str
    source: str
    note: str

    @property
    def territory_id(self) -> str:
        return f"r-{self.oktmo}{VARIANTS[self.variant]}"


def load_alias_file(path: Path = ALIAS_FILE) -> list[AliasRow]:
    with path.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != ALIAS_COLUMNS:
            raise ValueError(f"{path}: columns must be {ALIAS_COLUMNS}, got {reader.fieldnames}")
        rows = []
        for line, row in enumerate(reader, start=2):
            item = AliasRow(**{k: (row[k] or "").strip() for k in ALIAS_COLUMNS})
            if not item.alias or not re.fullmatch(r"\d{8}", item.oktmo):
                raise ValueError(f"{path}:{line}: alias and an 8-digit oktmo are required")
            if item.variant not in VARIANTS:
                raise ValueError(f"{path}:{line}: variant must be one of {sorted(VARIANTS)}")
            if not item.note:
                raise ValueError(f"{path}:{line}: every row needs a note")
            rows.append(item)
    keys = Counter((normalize_name(r.alias), r.source) for r in rows)
    duplicates = [key for key, n in keys.items() if n > 1]
    if duplicates:
        raise ValueError(f"{path}: duplicate alias rows {duplicates}")
    return rows


@dataclass(frozen=True)
class Resolution:
    territory_id: str
    basis: str  # 'alias_file' or 'name'

    @property
    def curated(self) -> bool:
        return self.basis == "alias_file"


class Resolver:
    """Resolves region-level names (country, federal districts, regions) to territory ids."""

    def __init__(self, territories: list[dict[str, object]], aliases: list[AliasRow]) -> None:
        ids = {str(t["id"]) for t in territories}
        self.by_name: dict[str, set[str]] = defaultdict(set)
        for t in territories:
            if t["kind"] in ("country", "federal_district", "region"):
                self.by_name[normalize_name(str(t["name"]))].add(str(t["id"]))
        self.aliases: dict[tuple[str, str], str] = {}
        broken = []
        for row in aliases:
            if row.territory_id not in ids:
                broken.append(f"{row.alias} -> {row.territory_id}")
            self.aliases[(normalize_name(row.alias), row.source)] = row.territory_id
        if broken:
            raise ValueError(f"{ALIAS_FILE}: rows point to unknown territories: {broken}")

    def resolve(self, name: str, source_id: str) -> Resolution | None:
        key = normalize_name(name)
        for source in (source_id, ""):
            if (key, source) in self.aliases:
                return Resolution(self.aliases[(key, source)], "alias_file")
        candidates = self.by_name.get(key, set())
        if len(candidates) == 1:
            return Resolution(next(iter(candidates)), "name")
        return None

    def resolve_all(self, names: dict[str, set[str]]) -> list[dict[str, object]]:
        """Resolve {source_id: {name, ...}}; returns territory_alias rows or raises."""
        rows, unresolved = [], []
        for source_id, spellings in sorted(names.items()):
            for name in sorted(spellings):
                found = self.resolve(name, source_id)
                if found is None:
                    unresolved.append((source_id, name))
                    continue
                rows.append(
                    {
                        "territory_id": found.territory_id,
                        "alias": name,
                        "source_id": source_id,
                        "curated": found.curated,
                        "basis": found.basis,
                    }
                )
        if unresolved:
            raise UnresolvedNames(unresolved)
        return rows


# Building the spine ------------------------------------------------------------------


def region_id(oktmo: str, name: str) -> str:
    composite = re.search(r"\(с\s+автономн", name, re.IGNORECASE)
    return f"r-{oktmo}" + ("-with-okrugs" if composite else "")


def federal_district_id(name: str) -> str:
    short = re.sub(r"\s*федеральный округ\s*$", "", name, flags=re.IGNORECASE)
    return "fd-" + slugify(short)


def oktmo_prefix(code: str) -> str:
    """Region part of an 8-digit OKTMO: 2 digits, or 3 for okrugs inside a region (118...)."""
    return code[:2] if code[2:] == "000000" else code[:3]


def _mode(values: list[str]) -> str | None:
    if not values:
        return None
    counts = Counter(values)
    best = max(counts.values())
    return min(v for v, n in counts.items() if n == best)


def build_spine(
    rc_objects: list[dict[str, object]],
    grant_regions: list[tuple[str, str, str]],
    settlements: list[dict[str, object]],
    municipalities: list[dict[str, object]],
    aliases: list[AliasRow],
) -> tuple[list[dict[str, object]], dict[str, set[str]]]:
    """Territories from the tochno.st datasets, plus every region name each source uses.

    rc_objects: current `rc_object` payloads; grant_regions: distinct (region, oktmo, okato)
    of winning applications; settlements: current `settlement_row` payloads;
    municipalities: one row per OKTMO with name, mun_type and region from mun_demography.
    Returns (territories, {source_id: names to resolve}).
    """
    territories: dict[str, dict[str, object]] = {}

    def add(tid: str, **fields: object) -> None:
        if tid in territories:
            raise ValueError(f"territory id {tid} built twice")
        row = {
            "id": tid,
            "kind": None,
            "name": None,
            "oktmo": None,
            "okato": None,
            "iso_3166_2": None,
            "parent_id": None,
            "lat": None,
            "lon": None,
            "valid_from": None,
            "valid_to": None,
            "origin_source_id": None,
        }
        row.update(fields)
        territories[tid] = row

    names: dict[str, set[str]] = defaultdict(set)

    # 1. Country, federal districts and regions from regions_collection.
    for obj in sorted(rc_objects, key=lambda o: str(o["object_name"])):
        name, level = str(obj["object_name"]), obj["object_level"]
        names["tochno_regions_collection"].add(name)
        origin = "tochno_regions_collection"
        if level == "Страна":
            add("ru", kind="country", name=name, origin_source_id=origin)
        elif level == "Федеральный округ":
            add(
                federal_district_id(name),
                kind="federal_district",
                name=name,
                parent_id="ru",
                origin_source_id=origin,
            )
        elif level == "Регион":
            add(
                region_id(str(obj["oktmo"]), name),
                kind="region",
                name=name,
                oktmo=obj["oktmo"],
                okato=obj["okato"],
                origin_source_id=origin,
            )
        else:
            raise ValueError(f"regions_collection: unknown object level {level!r} for {name}")

    # 2. Regions that only the grants data has, with the codes it gives.
    rc_codes = {str(t["oktmo"]) for t in territories.values() if t["kind"] == "region"}
    for region, oktmo, okato in sorted(grant_regions):
        names["tochno_pres_grants"].add(region)
        if oktmo not in rc_codes:
            add(
                f"r-{oktmo}",
                kind="region",
                name=region,
                oktmo=oktmo,
                okato=okato,
                parent_id="ru",
                origin_source_id="tochno_pres_grants",
            )

    resolver = Resolver(list(territories.values()), aliases)

    def resolve(name: str, source_id: str) -> str:
        found = resolver.resolve(name, source_id)
        if found is None:
            raise UnresolvedNames([(source_id, name)])
        return found.territory_id

    # 3. ISO 3166-2 codes and federal districts from settlements (most frequent value per
    # region: a few rows in the file carry another region's code).
    iso: dict[str, list[str]] = defaultdict(list)
    districts: dict[str, list[str]] = defaultdict(list)
    unresolved = []
    for row in settlements:
        name = str(row["region"])
        names["tochno_settlements"].add(name)
        found = resolver.resolve(name, "tochno_settlements")
        if found is None:
            unresolved.append(("tochno_settlements", name))
            continue
        iso[found.territory_id].append(str(row["region_iso_code"] or ""))
        if row["federal_district"]:
            districts[found.territory_id].append(str(row["federal_district"]))
    for row in municipalities:
        names["tochno_mun_demography"].add(str(row["region"]))
    if unresolved:
        raise UnresolvedNames(unresolved)

    for tid, codes in iso.items():
        # Crimea and Sevastopol carry the placeholder 'ISO': they get no code.
        code = _mode(codes)
        territories[tid]["iso_3166_2"] = code if code and code.startswith("RU-") else None
    taken = Counter(t["iso_3166_2"] for t in territories.values() if t["iso_3166_2"])
    if any(n > 1 for n in taken.values()):
        raise ValueError(
            f"ISO 3166-2 codes assigned twice: {[c for c, n in taken.items() if n > 1]}"
        )
    for tid, values in districts.items():
        district = _mode(values)
        territories[tid]["parent_id"] = resolve(f"{district} федеральный округ", "")
    for tid, t in territories.items():
        if t["kind"] == "region" and tid.endswith("-with-okrugs"):
            t["parent_id"] = territories[tid.removesuffix("-with-okrugs")]["parent_id"]
        elif t["kind"] == "region" and t["parent_id"] is None:
            t["parent_id"] = "ru"

    # 4. Municipalities: parent region by OKTMO prefix (composite regions excluded).
    prefixes = {
        oktmo_prefix(str(t["oktmo"])): tid
        for tid, t in territories.items()
        if t["kind"] == "region" and not tid.endswith("-with-okrugs")
    }

    def region_by_code(code: str) -> str:
        for length in (3, 2):
            tid = prefixes.get(code[:length])
            if tid and len(oktmo_prefix(str(territories[tid]["oktmo"]))) == length:
                return tid
        raise ValueError(f"no region for OKTMO {code}")

    for row in sorted(municipalities, key=lambda r: str(r["oktmo"])):
        code = str(row["oktmo"])
        add(
            f"m-{code}",
            kind="municipality",
            name=row["municipality"],
            oktmo=code,
            parent_id=region_by_code(code),
            origin_source_id="tochno_mun_demography",
        )

    # 5. Named settlements (rows with a settlement name; the file also has rows for
    # unnamed remainders such as «прочие сельские населенные пункты»).
    groups: dict[tuple[str, str], list[dict[str, object]]] = defaultdict(list)
    for row in settlements:
        name = str(row["settlement_name"] or "")
        if name in ("", "Значение отсутствует") or name.startswith("прочие "):
            continue
        groups[(str(row["oktmo"]), name)].append(row)
    names_per_code = Counter(code for code, _ in groups)
    for (code, name), rows in sorted(groups.items()):
        tid = f"s-{code}" if names_per_code[code] == 1 else f"s-{code}-{slugify(name)}"
        coords = _mode([f"{r['geo_lat']},{r['geo_lon']}" for r in rows if r["geo_lat"]])
        lat, lon = (float(v) for v in coords.split(",")) if coords else (None, None)
        # OKTMO: 2 digits region, 3 municipal district or okrug, 3 settlement-level
        # municipality, 3 locality. mun_demography holds the district/okrug level.
        parent = next(
            (p for p in (f"m-{code[:8]}", f"m-{code[:5]}000") if p in territories),
            None,
        ) or region_by_code(code[:8].ljust(8, "0"))
        add(
            tid,
            kind="settlement",
            name=name,
            oktmo=code,
            okato=_mode([str(r["okato"]) for r in rows if r["okato"]]),
            parent_id=parent,
            lat=lat,
            lon=lon,
            origin_source_id="tochno_settlements",
        )

    return list(territories.values()), names
