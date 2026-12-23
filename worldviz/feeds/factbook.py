"""Languages, religions, ethnic groups, fuels, capitals, area and armed forces from the last edition of the CIA World Factbook (public domain).

For places that the World Bank leaves out, such as Taiwan and small territories, it also gives population and economy.

The Factbook closed in February 2026, so these facts will not change here. They move slowly and
each carries its year. Replace a row by hand when a newer census is published: this feed then leaves it alone.
"""
from __future__ import annotations

import html
import json
import re

from ..merge import merge
from ..model import Ref, write_series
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


SIZES = {"thousand": 1e3, "million": 1e6, "billion": 1e9, "trillion": 1e12}
AMOUNT = r"(-?[\d,]*\.?\d+)(?: (thousand|million|billion|trillion))?"

#        file               part of the book       heading                              smaller heading    section         fact                            unit
FIGURES = [
    ("gdp", "Economy", "GDP (official exchange rate)", "", "Economy", "GDP", "US dollars"),
    ("exports", "Economy", "Exports", "", "Economy", "Exports of goods and services", "US dollars"),
    ("imports", "Economy", "Imports", "", "Economy", "Imports of goods and services", "US dollars"),
    ("growth", "Economy", "Real GDP growth rate", "", "Economy", "GDP growth", "percent in a year"),
    ("inflation", "Economy", "Inflation rate (consumer prices)", "", "Economy", "Inflation", "percent in a year"),
    ("unemployment", "Economy", "Unemployment rate", "", "Economy", "Unemployment", "percent of the labour force"),
    ("population", "People and Society", "Population", "total", "Demographics", "Population", "people"),
    ("over-65", "People and Society", "Age structure", "65 years and over", "Demographics", "Aged 65 and over", "percent"),
    ("fertility", "People and Society", "Total fertility rate", "", "Demographics", "Births per woman", "children"),
    ("life-expectancy", "People and Society", "Life expectancy at birth", "total population", "Demographics", "Life expectancy at birth", "years"),
    ("urban", "People and Society", "Urbanization", "urban population", "Demographics", "Living in towns and cities", "percent"),
]
OLDEST = "2018"   # an older figure says little about today
RECENT = "2022"   # what a country spends on its army changes faster: Ukraine's was 4% of GDP in 2021
# Taiwan's GDP there is far below the official figure, and Jersey and Guernsey both get the sum of the two.
WRONG = {("taiwan", "gdp"), ("jersey", "gdp"), ("guernsey", "gdp")}


def words(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html.unescape(text or ""))).strip()


def amount(number: str, size: str | None) -> float:
    return float(number.replace(",", "")) * SIZES.get(size or "", 1)


def show(v: float) -> str:
    return f"{v:.0f}" if abs(v) >= 1000 else f"{v:.2f}".rstrip("0").rstrip(".")


def years(part: dict, inner: str = "") -> dict[str, str]:
    """{year: value} from texts such as '2.5% of GDP (2025 est.)', of which a heading has one or a few."""
    texts = [part.get(inner, {})] if inner in part else [part] if "text" in part else [v for k, v in part.items() if re.search(r" \d{4}$", k)] if not inner else []
    out = {}
    for t in texts:
        m = re.match(rf"\$?{AMOUNT}\b.*?\((\d{{4}})(?: est\.)?\)", words(t.get("text")))
        if m and m[3] >= OLDEST:
            out[m[3]] = show(amount(m[1], m[2]))
    return out


def capital(text: str) -> str:
    """The capital, or several with what each is for, without the Factbook's other remarks."""
    out = []
    for part in re.split(r"[;,] (?=[^()]*(?:\(|$))", re.sub(r"\bnote\b.*", "", words(text)).replace(", D.C.", " D.C.").strip(" ;,")):
        role = re.search(r"\(([^()]*(?:capital|seat)[^()]*)\)", re.sub(r"\[[^]]*\] ?", "", part))
        name = re.sub(r" ?\(.*| in Romanian.*", "", part).strip()
        if name.startswith("no official") or " is the " in name:   # Nauru has none, and Myanmar's is told in a sentence
            return ""
        if name:
            out.append(f"{name} ({role[1]})" if role else name)
    return "; ".join(out)


def soldiers(text: str) -> tuple[str, str] | None:
    """(how many are active, year). A range stays a range: '40-50,000 active' is 40000-50000."""
    text = words(text)
    m = re.search(rf"(?:approximately|estimated|as many as|about|has|up to)? ?{AMOUNT}(?:-{AMOUNT})? (?:total )?(?:active|personnel|Regular)", text)
    year = re.search(r"\((\d{4})\)\s*$", text)
    if not m or not year or re.search(r"authorized|planned", text[: m.end()]):   # what an army may become is not what it is
        return None
    # the word 'million' goes with both numbers of '1.1-1.2 million', and only with the second of '850,000-1 million'
    low, high = amount(m[1], m[2] or ("" if "," in m[1] else m[4])), amount(m[3], m[4]) if m[3] else 0
    if high and low < 1000 <= high:   # '40-50,000' leaves out the thousands of the first number
        low *= 1000
    return (f"{low:.0f}-{high:.0f}" if high else f"{low:.0f}"), year[1]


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
    spending: dict = {}
    extra: dict = {}
    source = lambda slug: PAGE + paths[slug]
    paths = {p.slug: p.meta.get("factbook") for p in pages}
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
        if page.kind not in ("country", "territory") or page.meta.get("to"):
            continue
        line = lambda fact, value, unit, year: {"Fact": fact, "Value": value, "Unit": unit, "Year": year, "Ref": "[^factbook]"}
        area = re.match(rf"{AMOUNT} sq km", next((words(v.get("text")) for k, v in book.get("Geography", {}).get("Area", {}).items() if k.strip() == "total"), ""))
        rows = [line("Capital", name, "", "")] if (name := capital(book.get("Government", {}).get("Capital", {}).get("name", {}).get("text", ""))) else []
        rows += [line("Area", show(amount(area[1], area[2])), "square kilometres", "")] if area and amount(area[1], area[2]) else []
        notes += merge(page, "Basics", "factbook", rows, [ref])
        army = book.get("Military and Security", {})
        rows = []
        if max(spent := years(army.get("Military expenditures", {})), default="") >= RECENT:
            spending[page.slug] = spent
            rows.append(line("Military spending", spent[max(spent)], "percent of GDP", max(spent)))
        if active := soldiers(army.get("Military and security service personnel strengths", {}).get("text", "")):
            rows.append(line("Active armed forces", active[0], "people", active[1]))
        notes += merge(page, "Defence", "factbook", rows, [ref])
        for section in ("Economy", "Demographics"):
            others = {r["Fact"] for r in page.tables.get(section, []) if r["By"] != "feed:factbook"}
            rows = []
            for file, chapter, heading, inner, where, fact, unit in FIGURES:
                if where == section and fact not in others and (page.slug, file) not in WRONG and (v := years(book.get(chapter, {}).get(heading, {}), inner)):
                    extra.setdefault(file, {})[page.slug] = v
                    rows.append(line(fact, v[max(v)], unit, max(v)))
            notes += merge(page, section, "factbook", rows, [ref])
    write_series("military-spending", spending, source, today)
    for file, fresh in extra.items():
        write_series(file, fresh, source, today)
    return notes
