"""Languages, religions, ethnic groups, oil, gas and coal from the last edition of the CIA World Factbook (public domain).

The Factbook closed in February 2026, so these facts will not change here. They move slowly and
each carries its year. Replace a row by hand when a newer census is published: this feed then leaves it alone.
"""
from __future__ import annotations

import html
import json
import re

from ..merge import merge
from ..model import Ref
from ..net import get

RAW = "https://raw.githubusercontent.com/factbook/factbook.json/master/"
PAGE = "https://github.com/factbook/factbook.json/blob/master/"
TOPICS = {"Languages": "Language", "Religions": "Religion", "Ethnic groups": "Ethnic group"}


# The Factbook's words, the unit on the page, and what one of its units is worth in ours
FUELS = [
    ("Petroleum", "total petroleum production", "Oil, production", "bbl/day", "barrels a day"),
    ("Natural gas", "production", "Natural gas, production", "cubic meters", "cubic metres a year"),
    ("Coal", "production", "Coal, production", "metric tons", "tonnes a year"),
]
SCALE = {"": 1, "thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}


def fuels(energy: dict) -> dict[str, tuple[float, str, str]]:
    """{resource: (value, unit, year)}"""
    out = {}
    for group, key, name, unit, ours in FUELS:
        text = energy.get(group, {}).get(key, {}).get("text", "")
        m = re.match(rf"([\d,.]+) ?(thousand|million|billion|trillion)? {re.escape(unit)} \((\d{{4}})", text)
        if m and (v := float(m[1].replace(",", "")) * SCALE[m[2] or ""]):
            out[name] = (v, ours, m[3])
    return out


def split(text: str) -> list[str]:
    """Commas and semicolons separate groups, but not inside brackets or numbers."""
    out, depth, cur = [], 0, ""
    for i, ch in enumerate(text):
        depth += (ch in "([") - (ch in ")]")
        if ch in ",;" and depth <= 0 and not (text[i - 1:i].isdigit() and text[i + 1:i + 2].isdigit()):
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return [x.strip() for x in [*out, cur] if x.strip()]


def groups(text: str) -> tuple[str, list[tuple[str, str]]]:
    text = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(text))).strip()
    text = re.split(r"\bnote\b ?\d* ?[:-]", text)[0].strip(" ;,")
    m = re.search(r"\((\d{4})(?: est\.?)?\)$", text)
    year = m[1] if m else ""
    text = text[: m.start()].strip() if m else text
    rows, seen = [], set()
    for part in split(text):
        # a number inside brackets belongs to a smaller group within this one
        outer = part
        while (inner := re.sub(r"\([^()]*\)", " ", outer)) != outer:
            outer = inner
        shares = re.findall(r"((?:less than |<|>)? ?(?:\d*\.)?\d+(?:-\d+(?:\.\d+)?)?%)", outer)
        name, share = part, ""
        if shares:
            name = re.sub(r"\s+", " ", part.replace(shares[0], " ", 1)).strip(" ,:")
            exact = re.fullmatch(r"((?:\d*\.)?\d+)%", shares[0].strip())
            share = f"{float(exact[1]):g}" if exact else ""
            if not exact:   # "95-98%" and "less than 1%" are kept in words
                name = f"{name} ({re.sub('^< ?', 'less than ', shares[0].strip())})"
        if len(name) > 90:   # never drop a group for a long explanation
            name = re.sub(r"\s+", " ", outer.replace(shares[0], " ", 1) if shares else outer).strip(" ,:")[:90].rstrip()
        name = name.removeprefix("and ")
        if name and name.lower() not in seen:
            seen.add(name.lower())
            rows.append((name[0].upper() + name[1:], share))
    return year, rows


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    if not any(p.meta.get("factbook") for p in pages):
        return notes
    world = fuels(json.loads(get(RAW + "world/xx.json"))["Energy"])
    for page in pages:
        path = page.meta.get("factbook")
        if not path:
            continue
        old = page.refs.get("factbook")
        book = json.loads(get(RAW + path))
        about = book["People and Society"]
        rows = []
        for key, topic in TOPICS.items():
            text = about.get(key, {})
            text = text.get("text") or text.get(key, {}).get("text") or ""
            year, found = groups(text)
            rows += [{"Topic": topic, "Group": g, "Share": s, "Year": year, "Ref": "[^factbook]"} for g, s in found]
        ref = Ref("factbook", f"CIA World Factbook, final edition: {page.name}", PAGE + path, "", old.checked if old else today, "feed:factbook")
        notes += merge(page, "People", "factbook", rows, [ref])
        rows = []
        for name, (v, unit, year) in fuels(book.get("Energy", {})).items():
            total = world.get(name)
            share = f"{v / total[0] * 100:.1f}" if total and total[2] == year else ""
            rows.append({"Resource": name, "Value": f"{v:.0f}", "Unit": unit, "World share": share, "Year": year, "Ref": "[^factbook]"})
        notes += merge(page, "Resources", "factbook", rows, [ref])
    return notes
