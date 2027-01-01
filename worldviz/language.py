"""The site in Swedish. The facts are the same: only the words around and in them change.

    swedish/words.csv   places, offices, resources, units and the texts on wiki pages
    swedish/names.csv   leaders and parties, mostly as Swedish Wikipedia calls them (`wikipedia` under `by`)

`kind` says what sort of word it is, because "Georgian" is a language and a people. `page` is only filled in for a name that
means somebody or something else on other pages. What has no Swedish word is shown in English, so a new name never breaks anything.
Introductions, sources and quotes stay in English. The website's own texts are in its `sv.json`.
"""
from __future__ import annotations

import csv
import re
import unicodedata
from collections.abc import Iterable

from .model import ROOT, Page

HOME = ROOT / "swedish"
COLUMNS = ["kind", "page", "english", "swedish", "by"]
TOPICS = {"Language": "language", "Religion": "religion", "Ethnic group": "ethnic"}
KINDS = {  # what sort of word each column holds
    "Name": "person", "Winner": "person", "Office": "office", "Party": "party", "Position": "position", "Chamber": "chamber", "Note": "note", "Fact": "fact", "Unit": "unit",
    "Country": "place", "Status": "status", "Topic": "topic", "Flow": "topic", "Kind": "topic", "Language": "language", "Resource": "resource", "Election": "election",
    "Level": "level", "Certainty": "certainty", "Place": "place", "Controlled by": "place", "Claimed by": "place",
}
SHARE = re.compile(r"[<>~]?\d[\d.,]*(?:\s?-\s?\d[\d.,]*)?\s?%?")


def kind(section: str, column: str, row: dict) -> str:
    """The sort of word in this cell, or nothing for numbers, dates and names that stay as they are."""
    if section == "Trade" and column == "Name":
        return "place" if row["Kind"] == "partner" else "trade"
    if section == "People" and column == "Group":
        return TOPICS.get(row["Topic"], "")
    if section == "Memberships" and column == "Group":
        return "group"
    if section == "Basics" and column == "Value":
        return "place" if row["Fact"] == "Capital" else ""
    return KINDS.get(column, "")


def bare(name: str) -> str:
    return re.sub(r"\s*\([^()]*\)", "", name).strip()


class English:
    code, path = "en", ""

    def word(self, kind: str, text: str, page: str = "") -> str:
        return text

    def spoken(self, text: str) -> str:
        """A language's name in the middle of a sentence."""
        return text

    def text(self, text: str, **values) -> str:
        return text.format(**values) if values else text

    def number(self, text: str) -> str:
        return text

    def percent(self, text: str) -> str:
        return f"{text}%"

    def order(self, name: str) -> str:
        """What to sort a name by."""
        return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower()


class Swedish(English):
    code, path = "sv", "sv/"

    def __init__(self, rows: Iterable[dict] | None = None):
        self.words = {(r["kind"], r["page"], r["english"]): r["swedish"] for r in (read() if rows is None else rows)}
        self.missing: set[tuple[str, str]] = set()

    def find(self, kind: str, text: str, page: str = "") -> str:
        return self.words.get((kind, page, text)) or self.words.get((kind, "", text), "")

    def word(self, kind: str, text: str, page: str = "") -> str:
        if not kind or not text:
            return text
        if kind in TOPICS.values():
            return self.group(kind, text)
        if found := self.find(kind, text, page):
            return found
        self.missing.add((kind, text))
        return text

    def spoken(self, text: str) -> str:
        name = self.word("language", text)
        return name[:1].lower() + name[1:] if name != text else name

    def group(self, kind: str, text: str) -> str:
        """A people, language or religion. The source adds remarks in brackets, which are translated only if every word of them can be."""
        if whole := self.find(kind, text) or self.find("common", text):
            return whole[0].upper() + whole[1:]
        main, _, rest = text.partition(" (")
        name = self.find(kind, main) or self.find("common", main)
        if not name:
            self.missing.add((kind, text))
            return text
        remark = self.remark(kind, rest.rstrip()) if rest else ""
        return name[0].upper() + name[1:] + (f" ({remark or rest}" if rest else "")

    def remark(self, kind: str, text: str) -> str:
        if m := re.fullmatch(r"less than ([\d.]+)%\)", text):
            return f"mindre än {self.percent(self.number(m[1]))})"
        if re.fullmatch(r"\d{4}(-\d\d)? ?est\.\)", text):
            return text.replace("est.", "uppskattning").replace("  ", " ")
        if not text.endswith(")") or "(" in text:
            return ""
        out = []
        for part in re.split(r"(; |, and |, | and )", text[:-1]):
            if part in ("; ", ", and ", ", ", " and "):
                out.append({", and ": " och ", " and ": " och "}.get(part, part))
                continue
            share = m[0] if (m := re.search(r"\s" + SHARE.pattern + "$", part)) else ""
            words, lead = part.removesuffix(share), ""
            for start, sv in (("includes ", "bland annat "), ("including ", "bland annat "), ("other ", "andra ")):
                if words.startswith(start) and not self.find(kind, words):
                    words, lead = words.removeprefix(start), sv
            found = self.find(kind, words) or self.find("common", words)
            if not found:
                return ""
            out.append(lead + found + share.replace(".", ",").replace("%", "\u00a0%"))
        return "".join(out) + ")"

    def text(self, text: str, **values) -> str:
        found = self.find("text", text)
        if not found:
            self.missing.add(("text", text))
        return (found or text).format(**values) if values else found or text

    def number(self, text: str) -> str:
        return re.sub(r"(?<=\d),(?=\d{3})", "\u00a0", text).replace(".", ",") if re.fullmatch(r"-?[\d,]+(\.\d+)?", text) else text

    def percent(self, text: str) -> str:
        return f"{text}\u00a0%"

    def order(self, name: str) -> str:
        """Å, ä and ö come after z."""
        return "".join({"å": "{", "ä": "|", "æ": "|", "ö": "}", "ø": "}"}.get(c) or "".join(x for x in unicodedata.normalize("NFKD", c) if not unicodedata.combining(x)) for c in unicodedata.normalize("NFC", name).lower())


def read() -> list[dict]:
    out = []
    for path in sorted(HOME.glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as f:
            out += csv.DictReader(f)
    return out


def check(rows: list[dict] | None = None) -> list[str]:
    """What is wrong in the two files."""
    bad, seen = [], set()
    for r in read() if rows is None else rows:
        at, key = f"swedish: {r['kind']} {r['english']}", (r["kind"], r["page"], r["english"])
        if not all(r.get(k) for k in ("kind", "english", "swedish", "by")):
            bad.append(f"{at}: only 'page' may be empty")
        if key in seen:
            bad.append(f"{at}: is there twice")
        seen.add(key)
        if r["kind"] == "text" and sorted(re.findall(r"{\w+}", r["english"])) != sorted(re.findall(r"{\w+}", r["swedish"] or "")):
            bad.append(f"{at}: needs the same words in braces in both languages")
    return bad


def terms(pages: list[Page]) -> Iterable[tuple[str, str, str]]:
    """(sort of word, word, page) for everything in the tables that may have a Swedish word."""
    for p in pages:
        yield "place", p.name, p.slug
        for section, rows in p.tables.items():
            for r in rows:
                for column, text in r.items():
                    if text and not text.startswith("= ") and (k := kind(section, column, r)):
                        yield k, text, p.slug


def for_map(sv: Swedish, pages: list[Page], more: Iterable[str] = ()) -> dict[str, dict[str, str]]:
    """{sort of word: {word: in Swedish}}, where a word that differs from page to page is written as page|word."""
    out: dict[str, dict[str, str]] = {}
    for k, text, slug in [*terms(pages), *(("place", x, "") for x in more)]:
        if (said := sv.word(k, text, slug)) != text:
            out.setdefault(k, {})[text if (k, slug, text) not in sv.words else f"{slug}|{text}"] = said
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


def missing(pages: list[Page]) -> dict[str, list[str]]:
    """{sort of word: what has no Swedish word, most used first}. Names of people and parties are usually right as they are."""
    sv, count = Swedish(), {}
    for k, text, slug in terms(pages):
        before = len(sv.missing)
        sv.word(k, text, slug)
        if (k, text) in sv.missing or len(sv.missing) > before:
            count[k, text] = count.get((k, text), 0) + 1
    out: dict[str, list[str]] = {}
    for k, text in sorted(count, key=lambda x: -count[x]):
        out.setdefault(k, []).append(text)
    return out
