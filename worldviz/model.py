"""Reads and writes wiki pages.

A page is ordinary markdown: front matter, prose, fact tables and footnotes.
Only the sections named in TABLES are read as facts; everything else is prose.
Writing a page back changes nothing except the tables and footnotes that were edited.
"""
from __future__ import annotations

import csv
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WIKI = ROOT / "wiki"
DATA = ROOT

LEADER = ["Name", "Office", "From", "To", "Ref", "By"]
TABLES = {
    "Names": ["Original name", "Language", "Ref", "By"],
    "Basics": ["Fact", "Value", "Unit", "Year", "Ref", "By"],
    "Governed by": ["Country", "Status", "From", "To", "Ref", "By"],
    "Real power": LEADER,
    "Head of state": LEADER,
    "Head of government": LEADER,
    "Leaders' parties": ["Name", "Party", "From", "To", "Ref", "By"],
    "Party positions": ["Party", "Position", "Ref", "By"],
    "Parliament": ["Chamber", "Party", "Seats", "From", "To", "Ref", "By"],
    "Party names": ["Party", "Original name", "Language", "Ref", "By"],
    "Memberships": ["Group", "Note", "From", "To", "Ref", "By"],
    "Defence": ["Fact", "Value", "Unit", "Year", "Ref", "By"],
    "People": ["Topic", "Group", "Share", "Year", "Ref", "By"],
    "Demographics": ["Fact", "Value", "Unit", "Year", "Ref", "By"],
    "Economy": ["Fact", "Value", "Unit", "Year", "Ref", "By"],
    "Trade": ["Flow", "Kind", "Name", "Value", "Unit", "Share", "Year", "Ref", "By"],
    "Energy": ["Fact", "Value", "Unit", "Year", "Ref", "By"],
    "Resources": ["Resource", "Value", "Unit", "World share", "Year", "Ref", "By"],
    "Presidential elections": ["Date", "Winner", "Ref", "By"],
    "Upcoming elections": ["Election", "Level", "Date", "Certainty", "Ref", "By"],
    "Ties": ["Topic", "What", "From", "To", "Ref", "By"],
    "Disputed places": ["Place", "Controlled by", "Claimed by", "From", "To", "Ref", "By"],
}
SERIES = ["country", "year", "value", "source", "retrieved"]  # columns of the files in series/
# Pinned supplemental releases fill missing years, never supersede a fresh primary
# observation. Keep them through normal World Bank, Eurostat and Factbook updates.
SUPPLEMENTAL = ("https://doi.org/10.34894/INZBF2", "https://population.un.org/wpp/",
                "https://data.un.org/Data.aspx?d=SNAAMA&", "https://eng.stat.gov.tw/News_Content.aspx?n=4302&s=232171",
                # censuses and yearbooks of former states
                "https://www.destatis.de/DE/Themen/Querschnitt/Jahrbuch/", "https://ww1.habsburger.net/", "https://publikacije.stat.gov.rs/",
                "https://nzhistory.govt.nz/", "https://md.teyit.org/", "https://www.gvoon.de/")


def supplemental(name: str, source: str) -> bool:
    return name in ("population", "gdp", "gdp-per-person", "gdp-maddison", "gdp-per-person-maddison") and source.startswith(SUPPLEMENTAL)
# What makes a row "the same row" when a feed updates it.
KEYS = {
    "Names": ("Language",),
    "Basics": ("Fact",),
    "Governed by": ("From",),
    "Real power": ("From",),
    "Head of state": ("Name", "From"),
    "Head of government": ("Name", "From"),
    "Parliament": ("Chamber", "Party", "From"),
    "Memberships": ("Group", "From"),
    "Defence": ("Fact",),
    "People": ("Topic", "Group"),
    "Demographics": ("Fact",),
    "Economy": ("Fact",),
    "Trade": ("Flow", "Kind", "Name"),
    "Energy": ("Fact",),
    "Resources": ("Resource",),
    "Leaders' parties": ("Name", "Party", "From"),
    "Party positions": ("Party",),
    "Party names": ("Party", "Language"),
    "Presidential elections": ("Date",),
    "Upcoming elections": ("Election",),
    "Ties": ("Topic", "What"),
    "Disputed places": ("Place", "From"),
}
# In "Real power", this name means "whoever held that office at the time".
DELEGATES = {"= Head of state": "Head of state", "= Head of government": "Head of government"}

REF_LINE = re.compile(
    r'^\[\^(?P<id>[a-z0-9-]+)\]: \[(?P<title>[^\]]+)\]\((?P<url>[^)\s]+)\)'
    r'(?: "(?P<quote>.*)")?'
    r'(?: \(checked (?P<checked>\d{4}-\d{2}-\d{2}) by (?P<by>[a-z0-9:-]+)\))?$'
)


class PageError(ValueError):
    pass


@dataclass
class Ref:
    id: str
    title: str
    url: str
    quote: str = ""
    checked: str = ""
    by: str = ""

    def line(self) -> str:
        s = f"[^{self.id}]: [{self.title}]({self.url})"
        if self.quote:
            s += f' "{self.quote}"'
        if self.checked:
            s += f" (checked {self.checked} by {self.by})"
        return s


@dataclass
class Page:
    path: Path
    meta: dict
    lines: list[str]
    tables: dict[str, list[dict]] = field(default_factory=dict)
    refs: dict[str, Ref] = field(default_factory=dict)
    problems: list[str] = field(default_factory=list)
    people: dict[str, str] = field(default_factory=dict)  # a leader's name on this page: where that leader's own page is. Filled in by `build`.

    @property
    def slug(self) -> str:
        return self.path.stem

    @property
    def kind(self) -> str:
        """country, territory, region, relation or other (such as the disputed places page)."""
        kinds = {"countries": "country", "territories": "territory", "relations": "relation"}
        if self.path.parent.name in kinds:
            return kinds[self.path.parent.name]
        return "region" if self.path.parent.parent.name == "regions" else "other"

    @property
    def name(self) -> str:
        return self.meta.get("name", self.slug)


def cells(line: str) -> list[str]:
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def refs_in(cell: str) -> list[str]:
    return re.findall(r"\[\^([^\]]+)\]", cell)


def parse(text: str, path: Path = Path("page.md")) -> Page:
    lines = text.rstrip("\n").split("\n")
    meta: dict = {}
    if lines[0] == "---":
        try:
            end = lines.index("---", 1)
        except ValueError:
            raise PageError(f"{path}: front matter is not closed with ---") from None
        for ln in lines[1:end]:
            key, sep, value = ln.partition(":")
            if not sep:
                raise PageError(f"{path}: front matter line is not 'key: value': {ln!r}")
            meta[key.strip()] = value.strip()
    page = Page(path, meta, lines)
    section = None
    i = 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("## "):
            section = ln[3:].strip()
        elif ln.startswith("[^"):
            m = REF_LINE.match(ln)
            if not m:
                page.problems.append(f"line {i + 1}: footnote is not in the expected form")
            elif m["id"] in page.refs:
                page.problems.append(f"line {i + 1}: footnote {m['id']} is defined twice")
            else:
                page.refs[m["id"]] = Ref(**{k: v or "" for k, v in m.groupdict().items()})
        elif ln.startswith("|") and section in TABLES:
            if section in page.tables:
                page.problems.append(f"line {i + 1}: '{section}' has more than one table")
            head = cells(ln)
            if head != TABLES[section]:
                page.problems.append(f"line {i + 1}: '{section}' needs the columns {' | '.join(TABLES[section])}")
            rows = []
            i += 2
            while i < len(lines) and lines[i].startswith("|"):
                vals = cells(lines[i])
                if len(vals) != len(TABLES[section]):
                    page.problems.append(f"line {i + 1}: expected {len(TABLES[section])} columns, found {len(vals)}")
                else:
                    rows.append(dict(zip(TABLES[section], vals)))
                i += 1
            page.tables[section] = rows
            continue
        i += 1
    return page


def load(path: Path) -> Page:
    return parse(path.read_text(encoding="utf-8"), path)


def load_all(wiki: Path = WIKI) -> list[Page]:
    files = [*sorted((wiki / "countries").glob("*.md")), *sorted((wiki / "territories").glob("*.md")), *sorted((wiki / "regions").glob("*/*.md")),
             *sorted((wiki / "relations").glob("*.md")), wiki / "disputed.md"]
    return [load(p) for p in files]


def key_countries(wiki: Path = WIKI) -> list[dict]:
    """The countries shown by default, from the table in key-countries.md."""
    rows = [cells(ln) for ln in (wiki / "key-countries.md").read_text(encoding="utf-8").split("\n") if ln.startswith("|")]
    return [dict(zip(("name", "map", "why"), r)) for r in rows[2:]]


def table_lines(section: str, rows: list[dict]) -> list[str]:
    cols = TABLES[section]
    return [
        "| " + " | ".join(cols) + " |",
        "|" + "---|" * len(cols),
        *("| " + " | ".join(str(r[c]).replace("|", "\\|") for c in cols) + " |" for r in rows),
    ]


def render(page: Page) -> str:
    """The page as text, with its current tables and footnotes put back in place."""
    out: list[str] = []
    section, done, i = None, set(), 0
    lines = page.lines
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("## "):
            section = ln[3:].strip()
        if ln.startswith("[^"):
            i += 1
            continue
        if ln.startswith("|") and section in TABLES and section not in done:
            while i < len(lines) and lines[i].startswith("|"):
                i += 1
            out += table_lines(section, page.tables.get(section, []))
            done.add(section)
            continue
        out.append(ln)
        i += 1
    while out and not out[-1].strip():
        out.pop()
    order = list(TABLES)
    for name in order:
        if page.tables.get(name) and name not in done:
            new = [f"## {name}", "", *table_lines(name, page.tables[name])]
            later = {f"## {x}" for x in order[order.index(name) + 1:]}
            spot = next((n for n, ln in enumerate(out) if ln in later), None)
            out = [*out, "", *new] if spot is None else [*out[:spot], *new, "", *out[spot:]]
    used = {r for rows in page.tables.values() for row in rows for r in refs_in(row["Ref"])}
    used |= {r for ln in out if not ln.startswith("|") for r in refs_in(ln)}
    # A footnote only a feed used goes away with its last row; hand-written ones stay for the checker to flag.
    keep = [r for r in page.refs.values() if r.id in used or not r.by.startswith("feed:")]
    if keep:
        out += ["", *(r.line() for r in keep)]
    return "\n".join(out) + "\n"


def save(page: Page) -> bool:
    text = render(page)
    if page.path.exists() and page.path.read_text(encoding="utf-8") == text:
        return False
    page.path.write_text(text, encoding="utf-8")
    return True


def holder(page: Page, section: str, day: str) -> dict | None:
    """The row in force on a day, following '= Head of ...' in Real power."""
    rows = [r for r in page.tables.get(section, []) if r["From"] <= day and (not r["To"] or r["To"] > day)]
    if not rows:
        return None
    row = rows[-1]
    return holder(page, DELEGATES[row["Name"]], day) if row["Name"] in DELEGATES else row


def write_series(name: str, fresh: dict[str, dict[str, str]], link: Callable[[str], str], today: str) -> None:
    """Replaces the yearly values of the pages in `fresh` ({slug: {year: value}}) and leaves other pages' alone."""
    path, old = DATA / "series" / f"{name}.csv", []
    if path.exists():
        with path.open(encoding="utf-8", newline="") as f:
            old = list(csv.DictReader(f))
    before = {(r["country"], r["year"]): r for r in old}
    rows = [r for r in old if not fresh.get(r["country"]) or
            (supplemental(name, r["source"]) and r["year"] not in fresh[r["country"]])]
    for slug, years in fresh.items():
        for year, value in years.items():
            was = before.get((slug, year))
            # an unchanged value keeps its old date, so that the difference in git shows only news
            source = link(slug)
            rows.append(was if was and was["value"] == value and
                        (not supplemental(name, was["source"]) or was["source"] == source)
                        else dict(zip(SERIES, (slug, year, value, source, today))))
    rows.sort(key=lambda r: (r["country"], r["year"]))
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, SERIES, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
