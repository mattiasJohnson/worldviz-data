"""Turns the wiki and the data files into the website in dist/."""
from __future__ import annotations

import csv
import hashlib
import html
import itertools
import json
import os
import re
import shutil
import unicodedata
import urllib.parse
from datetime import date
from pathlib import Path

from . import language, people
from .feeds import worldbank
from .feeds.party_names import CALLED
from .feeds.wikidata import KNOWN, name as plain_name
from .model import DATA, DELEGATES, LEADER, ROOT, TABLES, Page, Ref, cells, key_countries, load_all, refs_in, supplemental

# The website's own files live in a repository of their own, which normally sits beside this one.
VIEW = Path(os.environ.get("WORLDVIZ_VIEW") or next((p for n in ("WorldViz", "worldviz") if (p := ROOT.parent / n / "view").is_dir()), ROOT.parent / "WorldViz" / "view"))
DIST = Path(os.environ.get("WORLDVIZ_DIST") or VIEW.parent / "dist")
# World Bank demographics go to the People view; energy-* and electricity-*
# are Energy, military-* is Defence, and the rest are Economy.
PEOPLE = tuple(file for file, _, section, _, _ in worldbank.WANTED if section == "Demographics")
SHOWN = {"Real power": "real", "Head of state": "state", "Head of government": "gov"}
esc = lambda s: html.escape(str(s), quote=True)

LANG = {name: code.split("-")[0] for code, name in CALLED.items()}
DAY = re.compile(r"\d{4}(-\d\d){0,2}")
ENGLISH, SWEDISH = language.English(), language.Swedish()
say: language.English = ENGLISH  # the language that pages are being written in; `build` writes them all once in each

def trusted(page: Page, row: dict) -> bool:
    """Only facts whose every source has been checked reach the map."""
    ids = refs_in(row["Ref"])
    return bool(ids) and all(i in page.refs and page.refs[i].checked for i in ids)


def rows(page: Page, section: str) -> list[dict]:
    out = []
    for r in page.tables.get(section, []):
        if trusted(page, r):
            out.append({**{k.lower(): v for k, v in r.items() if k not in ("Ref", "By")}, "src": refs_in(r["Ref"])})
    return out


def sources(page: Page, used) -> dict:
    """The footnotes behind these rows: {id: [title, link, day checked]}"""
    ids = {i for r in used for i in [*r["src"], *r.get("why", [])]}
    return {r.id: [r.title, r.url, r.checked] for r in page.refs.values() if r.id in ids}


def office_rows(page: Page) -> dict:
    """The three office lists, with '= Head of ...' replaced by the people who held that office."""
    out = {short: rows(page, name) for name, short in SHOWN.items()}
    real = []
    for r in out["real"]:
        if r["name"] not in DELEGATES:
            real.append(r)
            continue
        for h in out[SHOWN[DELEGATES[r["name"]]]]:
            if (not r["to"] or h["from"] < r["to"]) and (not h["to"] or h["to"] > r["from"]):
                real.append({**h, "from": max(h["from"], r["from"]),
                             "to": min(filter(None, (h["to"], r["to"])), default=""), "why": r["src"]})
    out["real"] = real
    return out


def own_names(page: Page) -> dict[str, list[list]]:
    """{party: [[its name in its own language, that language's code, the sources]]}"""
    out: dict[str, list] = {}
    for r in rows(page, "Party names"):
        out.setdefault(r["party"], []).append([r["original name"], LANG.get(r["language"], ""), r["src"]])
    return out


def behind_names(page: Page, parties) -> list[dict]:
    """The rows that say what these parties are called, for `sources`."""
    return [r for r in rows(page, "Party names") if r["party"] in parties]


def own_html(names: list[list], shown: str = "") -> str:
    """`shown` is the name it is already called by here: no need to say it twice."""
    return "".join(f' <small lang="{esc(code)}" dir="auto">{esc(n)}</small>' for n, code, _ in names if n != shown)


def place_names(page: Page, found: list[dict]) -> list[tuple[str, str, list[str], list[dict]]]:
    """[(name, its language's code, the languages it is the name in, the rows)] for rows of the table "Names": some languages share a name."""
    out: dict[str, list[dict]] = {}
    for r in found:
        out.setdefault(r.get("Original name") or r["original name"], []).append(r)
    spoken = lambda r: r.get("Language") or r["language"]
    return [(n, LANG.get(spoken(rs[0]), ""), [spoken(r) for r in rs], rs) for n, rs in out.items()]


def own_line(page: Page) -> str:
    """What a place is called in its own languages, for under its page's title."""
    found = [r for r in page.tables.get("Names", []) if r["Original name"] != called(page)]
    if not found:
        return ""
    wait = "" if all(trusted(page, r) for r in found) else " wait"
    return f'<p id="names" class="own{wait}">' + ", ".join(f'<span><bdi lang="{esc(code)}">{esc(n)}</bdi> <small>({esc(say.text(" and ").join(say.spoken(x) for x in langs))})</small></span>' for n, code, langs, _ in place_names(page, found)) + " " \
        + mark(list(dict.fromkeys(i for r in found for i in refs_in(r["Ref"]))), found[0]["By"]) + "</p>"


def votes(page: Page) -> list[dict]:
    """The days on which its parliament was elected, each once."""
    out: dict[str, dict] = {}
    for r in rows(page, "Parliament"):
        out.setdefault(r["from"], {"date": r["from"], "src": r["src"]})
    return [out[d] for d in sorted(out)]


def by_hand(pages: list[Page]) -> dict:
    """{series: [(page, year, value, source, day checked)]} from rows that an agent or a person wrote, so that a correction on a page also reaches the map."""
    names = {(section, fact): file for file, _, section, fact, _ in worldbank.WANTED} | {("Defence", "Military spending"): "military-spending", ("Defence", "Nuclear warheads"): "military-nuclear"}
    out: dict = {}
    for p in pages:
        for (section, fact), file in names.items():
            for r in p.tables.get(section, []):
                if r["Fact"] == fact and not r["By"].startswith("feed:") and trusted(p, r):
                    ref = p.refs[refs_in(r["Ref"])[0]]
                    out.setdefault(file, []).append((p.slug, int(r["Year"][:4]), float(r["Value"]), ref.url, ref.checked))
    return out


# Two sources can count differently, such as another exchange rate or other islands. Where the years of a supplement meet
# the main source with a step larger than this, they are left off the map: the line would show a change that never happened.
STEP = {"population": 1.2, "gdp": 2, "gdp-per-person": 2}


def joined(name: str, rows: list[tuple]) -> list[tuple]:
    """The (year, value, source, day) rows in order, without the supplements that do not fit the main source beside them."""
    out, rows = [], sorted(rows)
    for extra, run in itertools.groupby(rows, lambda r: supplemental(name, r[2])):
        run = list(run)
        i, j = rows.index(run[0]), rows.index(run[-1]) + 1
        meets = [(rows[i - 1], run[0])] if extra and i else []
        meets += [(run[-1], rows[j])] if extra and j < len(rows) else []
        if all(max(a[1], b[1]) <= STEP[name] * min(a[1], b[1]) for a, b in meets):
            out += run
    return out


def series(wanted, own: dict | None = None) -> dict:
    """{page: {series: values}} for the files whose name `wanted` accepts, with the values in `own` put in place.

    `source` and `retrieved` belong to the newest year. Where years differ, `sources` lists [first year, source, day] for each stretch.
    """
    found: dict = {}
    for path in sorted((DATA / "series").glob("*.csv")):
        if not wanted(path.stem) or path.stem.endswith("-maddison"):  # the map has no view for Maddison's GDP yet
            continue
        with path.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                found.setdefault(r["country"], {}).setdefault(path.stem, {})[int(r["year"])] = (float(r["value"]), r["source"], r["retrieved"])
    for file, rows in (own or {}).items():
        for slug, year, value, source, checked in rows if wanted(file) else ():
            found.setdefault(slug, {}).setdefault(file, {})[year] = (value, source, checked)
    out: dict = {}
    for slug, files in found.items():
        for file, years in files.items():
            rows = joined(file, [(y, *v) for y, v in years.items()])
            stretches = [[y, *k] for k, g in itertools.groupby(rows, lambda r: r[2:]) for y in [next(g)[0]]]
            out.setdefault(slug, {})[file] = {"source": rows[-1][2], "retrieved": rows[-1][3], "rows": [[y, v] for y, v, _, _ in rows]} | ({"sources": stretches} if len(stretches) > 1 else {})
    return out


# ---- wiki pages as HTML

LONG = 12  # rows a table shows before "Show all"
# The map numbers follow the Gleditsch and Ward list of states, which counts through the world part by part.
AREAS = ((21, "North America"), (66, "Caribbean"), (95, "Mexico and Central America"), (199, "South America"), (399, "Europe"), (626, "Africa"), (899, "Asia"), (999, "Oceania"))
MOVED = {371: "Asia", 372: "Asia", 373: "Asia", 651: "Africa"}
ORDER = ("Europe", "Asia", "Africa", "North America", "Mexico and Central America", "Caribbean", "South America", "Oceania", "Territories", "Former states", "Elsewhere")
MARK = re.compile(r"(?:\[\^[a-z0-9-]+\])+")


def called(page: Page) -> str:
    """What this page is about, in the language of the moment."""
    return say.word("place", page.name, page.slug)


def area(page: Page) -> str:
    if page.kind == "territory":
        return "Territories"
    if page.meta.get("to"):
        return "Former states"
    n = str(page.meta.get("map", ""))
    return page.meta.get("area") or (MOVED.get(int(n)) or next((a for last, a in AREAS if int(n) <= last), "Elsewhere") if n.isdigit() else "Elsewhere")


def anchor(text: str) -> str:
    plain = "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")


def mark(ids: list[str], by: str = "") -> str:
    """The small sign that opens the sources of one fact. Without scripts it leads to the list at the end of the page."""
    if not ids:
        return ""
    who = f' data-by="{esc(by)}"' if by else ""
    return f'<a class="s" href="#src-{esc(ids[0])}" data-src="{esc(" ".join(ids))}"{who} aria-label="{say.text("Source")}">i</a>'


def inline(text: str) -> str:
    s = esc(text)
    s = MARK.sub(lambda m: mark(refs_in(m[0])), s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*|[a-z0-9./_-]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)


def short(n: int) -> str:
    """676540484618 as 676.5 billion. The page's markdown keeps every digit."""
    for size, word in ((10**12, "trillion"), (10**9, "billion"), (10**6, "million")):
        if n >= size:
            return f"{say.number(f'{n / size:,.1f}')} {say.text(word)}"
    return say.number(f"{n:,}")


def table(page: Page, section: str, head: list[str], found: list[list[str]]) -> str:
    """A table for readers: newest first, no empty columns, and the sources behind one small sign in each row."""
    if section not in TABLES:
        return ('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{esc(say.text(h))}</th>" for h in head) + "</tr></thead><tbody>"
                + "".join("<tr>" + "".join(f"<td>{inline(v)}</td>" for v in vals) + "</tr>" for vals in found) + "</tbody></table></div>")
    facts = [dict(zip(head, vals)) for vals in found]
    if when := next((h for h in ("From", "Date") if h in head and section != "Upcoming elections"), ""):
        facts.sort(key=lambda r: r[when], reverse=True)
    ongoing = TABLES[section] is LEADER or section == "Governed by"
    with_own = "Party" in head and section != "Party names"
    own = own_names(page) if with_own else {}
    shown = [h for h in head if h not in ("Ref", "By", "Unit") and (any(r[h] for r in facts) or h == "To" and ongoing)]

    caption = ""
    if "Office" in shown and len(offices := {r["Office"] for r in facts}) == 1:
        caption = f"<caption>{esc(say.word("office", offices.pop(), page.slug))}</caption>"
        shown.remove("Office")

    def cell(r: dict, h: str) -> str:
        v = r[h]
        exact = ""
        if h in ("Value", "Seats") and v.isdigit():
            exact, v = say.number(f"{int(v):,}"), short(int(v))
        elif h == "Value":
            v = say.number(v)
        if h == "Value" and r.get("Unit"):
            v = f"{v} {say.word('unit', r['Unit'])}"
        if h in ("Share", "World share") and v:
            v = say.percent(say.number(v))
        if v in DELEGATES:
            now = next((o["Name"] for o in reversed(page.tables.get(DELEGATES[v], [])) if not o["To"] and trusted(page, o)), "") if not r["To"] else ""
            v = say.text(f"Whoever is {DELEGATES[v].lower()}") + (f", {say.text('now')} {say.word('person', now, page.slug)}" if now else "")
        if h == "To" and ongoing and not v:
            v = say.text("now")
        known, v = v, say.word(kind, v, page.slug) if (kind := language.kind(section, h, r)) and v == r[h] else v
        if h in ("Name", "Winner") and known in page.people:
            return f'<td><a href="{esc(page.people[known])}">{esc(v)}</a></td>'
        if h == "Party" and known in own:
            return f"<td>{inline(v)}{own_html(own[known], language.bare(v))}</td>"
        return f"<td{' class=d' if DAY.fullmatch(v) else ''}{f' title={chr(34)}{exact}{chr(34)}' if exact and exact not in v else ''}>{inline(v)}</td>"

    trs, used = [], set()
    for n, r in enumerate(facts):
        id = f"{anchor(section)}-{anchor(r[shown[0]])}"
        id = "" if id in used else (used.add(id) or f' id="{id}"')
        kind = " ".join(filter(None, ("wait" if not trusted(page, r) else "", "more" if n >= LONG else "")))
        trs.append(f"<tr{id}{f' class={chr(34)}{kind}{chr(34)}' if kind else ''}>" + "".join(cell(r, h) for h in shown) + f'<td class="i">{mark(list(dict.fromkeys([*refs_in(r["Ref"]), *(i for o in own.get(r.get("Party"), []) for i in o[2])])), r["By"])}</td></tr>')
    return (f'<div class="scroll"><table>{caption}<thead><tr>' + "".join(f"<th>{esc(say.text(h))}</th>" for h in shown) + "<th></th></tr></thead><tbody>" + "".join(trs) + "</tbody></table></div>")


def body(page: Page) -> str:
    lines, out, para, items, section = page.lines, [], [], [], None
    english = "" if say.code == "en" else ' lang="en"'
    start = lines.index("---", 1) + 1 if lines[0] == "---" else 0

    def flush():
        if para:
            out.append(f"<p{english}>{inline(' '.join(para))}</p>")
            para.clear()
        if items:
            out.append(f"<ul{english}>" + "".join(f"<li>{inline(i)}</li>" for i in items) + "</ul>")
            items.clear()

    i = start
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("[^"):
            pass
        elif m := re.match(r"(#{1,4}) (.*)", ln):
            flush()
            section = m[2].strip()
            if section == "Names":  # shown under the title, by `own_line`
                i += 1
                continue
            out.append(f'<h{len(m[1])} id="{anchor(section)}">{esc(called(page)) if len(m[1]) == 1 else inline(say.text(section)) if section in TABLES else inline(m[2])}</h{len(m[1])}>')
        elif ln.startswith("|"):
            flush()
            head, i, found = cells(ln), i + 2, []
            while i < len(lines) and lines[i].startswith("|"):
                found.append(cells(lines[i]))
                i += 1
            if section != "Names":
                out.append(table(page, section, head, found))
            continue
        elif ln.startswith("- "):
            if para:
                flush()
            items.append(ln[2:])
        elif not ln.strip():
            flush()
        else:
            if items:
                flush()
            para.append(ln.strip())
        i += 1
    flush()
    return "\n".join(out)


def footnotes(page: Page) -> str:
    if not page.refs:
        return ""
    out = [f'<details id="sources"><summary>{say.text("All sources and checks")} ({len(page.refs)})</summary><ol class="src">']
    for r in page.refs.values():
        quote = f'<q lang="">{esc(r.quote)}</q>' if r.quote else ""
        state = f"{say.text('Checked {day}', day=esc(r.checked))} {checker(r.by)}." if r.checked else f"<b>{say.text('Waiting for its second check, so not on the map.')}</b>"
        out.append(f'<li id="src-{esc(r.id)}"><a href="{esc(r.url)}">{esc(r.title)}</a> {quote} <small>{state}</small></li>')
    return "\n".join(out) + "</ol></details>"


def checker(by: str) -> str:
    return say.text("when it was fetched from the database" if by.startswith("feed:") else "by an agent" if by == "agent" else "by a person")


def article(page: Page, cfg: dict, states: list[Page], regions: list[Page]) -> str:
    """A wiki page: where you are, the ways on, and then the facts."""
    inner = body(page)
    title, _, rest = inner.partition("</h1>")
    parts = re.findall(r'<h2 id="([^"]+)">([^<]+)', rest)
    inside = [r for r in regions if r.meta.get("country") == page.slug]
    home = next((p for p in states if p.slug == page.meta.get("country")), None)
    wiki = esc(cfg["wiki_url"])
    crumbs = f'<a href="{wiki}">Wiki</a>' + (f' › <a href="{wiki}{home.slug}/">{esc(called(home))}</a>' if home else f' › <a href="{wiki}#{anchor(area(page))}">{say.text(area(page))}</a>' if page.kind in ("country", "territory") else "")
    if inside:
        parts.append(("regions", say.text("Regions")))
        rest += f'<h2 id="regions">{say.text("Regions")}</h2>' + listing(inside, cfg)
    on_map = f'<a class="go" href="{esc(cfg["map_url"])}#{page.slug}">{say.text("See it on the map")}</a>' if page.kind in ("country", "territory") else ""
    jump = '<div class="jump">' + "".join(f'<a href="#{i}">{t}</a>' for i, t in parts) + "</div>" if len(parts) > 2 else ""
    return f'<p class="crumbs">{crumbs}</p><header>{picture(page, cfg)}{title}</h1>{on_map}</header>{own_line(page)}{jump}{rest}{footnotes(page)}{history(page, cfg)}'


# ---- a page for every leader: nothing but facts from the tables

def leaders(pages: list[Page]) -> list[dict]:
    """Everybody in an office on these pages whom Wikidata knows, with what the pages say about them. Only facts that may be on the map."""
    facts, photos = ({r["id"]: r for r in people.read(f)} for f in ("facts.csv", "photos.csv"))
    known = json.loads(KNOWN.read_text(encoding="utf-8")) if KNOWN.exists() else {}
    found: dict[str, dict] = {}
    who = people.everyone(pages)
    for p in pages:
        terms, party, won = office_rows(p), rows(p, "Leaders' parties"), rows(p, "Presidential elections")
        for n in dict.fromkeys(r["name"] for rs in terms.values() for r in rs):
            if not (q := who.get((p.slug, n))):
                continue
            l = found.setdefault(q, {"id": q, "called": [], "offices": [], "party": [], "won": [], "refs": {}, "fact": facts.get(q, {}), "photo": ph if (ph := photos.get(q)) and ph["file"] else None})
            l["called"].append((p.slug, n))
            held: dict[tuple, dict] = {}
            for section, short in SHOWN.items():
                for r in terms[short]:
                    if r["name"] == n:
                        h = held.setdefault((r["office"], r["from"], r["to"]), {"page": p, "office": r["office"], "from": r["from"], "to": r["to"], "as": [], "src": []})
                        h["as"].append(section)
                        h["src"] += [*r["src"], *r.get("why", [])]
            l["offices"] += held.values()
            l["party"] += [{"page": p, **r} for r in party if r["name"] == n and r["party"] not in [x["party"] for x in l["party"] if x["from"] == r["from"]]]
            l["won"] += [{"page": p, **r} for r in won if r["winner"] == n]
    for q, l in found.items():
        names = [n for _, n in l["called"]]
        l["name"] = max(dict.fromkeys(names), key=names.count)
        if " " not in l["name"] and q in known:  # "Philippe" is enough on Belgium's page, but not on a page of his own
            l["name"] = plain_name(dict(zip(("title", "label"), known[q]))) or l["name"]
    same: dict[str, list] = {}
    for l in found.values():
        same.setdefault(anchor(l["name"]), []).append(l)
    for slug, ls in same.items():
        for l in ls:
            l["slug"] = slug if len(ls) == 1 and slug else f"{slug}-{l['id'].lower()}"
    return list(found.values())


def credit(photo: dict) -> str:
    return ", ".join(filter(None, (photo["author"], photo["licence"])))


def leader_name(l: dict) -> str:
    """The name on a leader's own page. In Swedish it is the one from the country's page, where that has a Swedish form."""
    return next((said for slug, n in l["called"] if (said := say.word("person", n, slug)) != n), l["name"])


def leader_page(l: dict, cfg: dict) -> str:
    page = Page(Path(l["slug"] + ".md"), {}, [])

    def src(p: Page, ids: list[str]) -> str:
        """The sign for these sources, which are footnotes on the country's page and get a list of their own here."""
        for i in ids:
            r = p.refs[i]
            page.refs.setdefault(f"{p.slug}-{i}", Ref(f"{p.slug}-{i}", r.title, r.url, r.quote, r.checked, r.by))
        return f'<td class="i">{mark(list(dict.fromkeys(f"{p.slug}-{i}" for i in ids)))}</td>'

    def grid(title: str, head: list[str], body: list[str]) -> str:
        return f'<h2 id="{anchor(title)}">{say.text(title)}</h2><div class="scroll"><table><thead><tr>' + "".join(f"<th>{say.text(h)}</th>" for h in head) + "<th></th></tr></thead><tbody>" + "".join(f"<tr>{b}</tr>" for b in body) + "</tbody></table></div>" if body else ""

    td = lambda v: f"<td{' class=d' if DAY.fullmatch(v) else ''}>{esc(v)}</td>"
    several = len({o["page"].slug for o in l["offices"]}) > 1  # with one country, the line above the name already says which
    at = lambda p: f'<td><a href="{esc(cfg["wiki_url"])}{p.slug}/">{esc(called(p))}</a></td>' if several else ""
    where = ["Country"] if several else []
    newest = lambda rs, k: sorted(rs, key=lambda r: r[k], reverse=True)
    f, ph, known, name = l["fact"], l["photo"], "", leader_name(l)
    if any(f.get(k) for k in ("born", "born in", "died")):
        page.refs["wikidata"] = Ref("wikidata", f"Wikidata: {l['name']}", f"https://www.wikidata.org/wiki/{l['id']}", "", f["retrieved"], f["by"])
        known = "".join(f"<tr><th>{say.text(t)}</th><td>{esc(v)}</td><td class=\"i\">{mark(['wikidata'], f['by'])}</td></tr>" for t, v in (("Born", f["born"]), ("Birthplace", say.word("place", f["born in"])), ("Died", f["died"])) if v)
    role = lambda o: ", ".join(say.text(s) for s in dict.fromkeys(o["as"])).capitalize()
    offices = grid("Offices", [*where, "Office", "Counts as", "From", "To"], [at(o["page"]) + td(say.word("office", o["office"], o["page"].slug)) + td(role(o)) + td(o["from"]) + td(o["to"] or say.text("now")) + src(o["page"], o["src"]) for o in newest(l["offices"], "from")])
    won = grid("Presidential elections won", ["Date", *where], [td(r["date"]) + at(r["page"]) + src(r["page"], r["src"]) for r in newest(l["won"], "date")])
    def named(r: dict) -> str:
        n = say.word("party", r["party"], r["page"].slug)
        return f'<td>{esc(n)}{own_html(own_names(r["page"]).get(r["party"], []), language.bare(n))}</td>'
    behind = lambda r: list(dict.fromkeys([*r["src"], *(i for o in own_names(r["page"]).get(r["party"], []) for i in o[2])]))
    party = grid("Party", ["Party", "From", "To"], [named(r) + td(r["from"]) + td(r["to"]) + src(r["page"], behind(r)) for r in newest(l["party"], "from")])
    figure = ""
    if ph:
        file = "https://commons.wikimedia.org/wiki/File:" + urllib.parse.quote(ph["file"].replace(" ", "_"))
        licence = f'<a href="{esc(ph["licence url"])}">{esc(ph["licence"])}</a>' if ph["licence url"].startswith("http") else esc(ph["licence"])
        figure = f'<figure><img src="{esc(cfg["files"])}photos/{esc(ph["picture"])}" alt="{esc(name)}"><figcaption><a href="{esc(file)}">{say.text("Photo")}</a>: {esc(ph["author"]) + ", " if ph["author"] else ""}{licence}</figcaption></figure>'
    first = newest(l["offices"], "from")[0]["page"]
    return (f'<p class="crumbs"><a href="{esc(cfg["wiki_url"])}">Wiki</a> › <a href="{esc(cfg["wiki_url"])}{first.slug}/">{esc(called(first))}</a></p><div class="leader">{figure}<div><h1>{esc(name)}</h1>'
            + (f"<table>{known}</table>" if known else "") + f"</div></div>{offices}{won}{party}{footnotes(page)}")


def leaders_now(states: list[Page], by_page: dict, cfg: dict) -> str:
    """Who leads each country today, with a photo where there is one."""
    found: dict[str, tuple] = {}
    for p in sorted((p for p in states if p.kind == "country" and not p.meta.get("to")), key=lambda p: say.order(called(p))):
        now = {r["name"]: r for short in ("gov", "state", "real") for r in office_rows(p)[short] if not r["to"]}
        for n, r in reversed(now.items()):
            if l := by_page.get(p.slug, {}).get(n):
                found.setdefault(l["slug"], (l, say.word("office", r["office"], p.slug), []))[2].append(called(p))
    out = []
    for l, office, places in found.values():  # one monarch can reign in fifteen countries
        name = leader_name(l)
        img = f'<img src="{esc(cfg["files"])}photos/{esc(l["photo"]["picture"])}" alt="" loading="lazy">' if l["photo"] else f'<i>{esc("".join(w[0] for w in (name.split()[0], name.split()[-1])))}</i>'
        out.append(f'<li><a href="{esc(cfg["wiki_url"])}leaders/{l["slug"]}/">{img}<span><b>{esc(name)}</b><small>{esc(places[0]) if len(places) == 1 else say.text("{n} countries", n=len(places))}{", " + esc(office) if office else ""}</small></span></a></li>')
    return f'<h1>{say.text("Leaders today")}</h1><p>{say.text("Heads of state, heads of government and whoever holds real power. Search above for anybody who held one of these offices before.")}</p><ul class="list faces">{"".join(out)}</ul>'


def listing(pages: list[Page], cfg: dict) -> str:
    flag = lambda p: f'<img src="{esc(cfg["files"])}flags/{esc(p.meta["flag"])}.svg" alt="" loading="lazy">' if p.meta.get("flag") else ""
    return '<ul class="list">' + "".join(f'<li><a href="{esc(cfg["wiki_url"])}{p.slug}/">{flag(p)}{esc(called(p))}</a></li>' for p in sorted(pages, key=lambda p: say.order(called(p)))) + "</ul>"


def front(states: list[Page], regions: list[Page], pairs: list[Page], other: list[Page], cfg: dict) -> str:
    groups = [(a, say.text(a), [p for p in states if area(p) == a]) for a in ORDER]
    groups += [(f"Regions of {p.name}", say.text("Regions of {country}", country=called(p)), [r for r in regions if r.meta.get("country") == p.slug]) for p in states]
    groups = [g for g in [*groups, ("Relations between countries", say.text("Relations between countries"), pairs), ("Other", say.text("Other"), other)] if g[2]]
    return ("<h1>Wiki</h1><p>" + say.text("Search above for a country, a leader, a party, a language or a resource. Or choose a page.") + "</p>"
            + '<div class="jump">' + "".join(f'<a href="#{anchor(a)}">{esc(t)}</a>' for a, t, _ in groups) + "</div>"
            + "".join(f'<h2 id="{anchor(a)}">{esc(t)}</h2>{listing(ps, cfg)}' for a, t, ps in groups))


def index(pages: list[Page], cfg: dict) -> dict:
    """What the search looks through. `facts` holds [page, words, what it is, where on the page or the address of a leader's page, and the English words where the first are not]."""
    kinds = {"country": "Country", "territory": "Territory", "region": "Region", "relation": "Relations"}
    names = {p.slug: called(p) for p in pages}
    facts: list[list] = []

    def add(n: int, kind: str, name: str, what: str, where: str) -> None:
        said = say.word(kind, name, pages[n].slug)
        facts.append([n, said, what, where, *([name] if said != name else [])])

    for n, p in enumerate(pages):
        for name, _, langs, _ in place_names(p, rows(p, "Names")):
            add(n, "", name, say.text("its name in {languages}", languages=say.text(" and ").join(say.spoken(x) for x in langs)), "names")
        seen: dict[str, dict] = {}
        for section in ("Head of government", "Head of state", "Real power"):
            for r in reversed(p.tables.get(section, [])):
                if r["Name"] not in DELEGATES:
                    s = seen.setdefault(r["Name"], {"office": say.word("office", r["Office"], p.slug) or say.text(section), "section": section, "terms": []})
                    if s["section"] == section:
                        s["terms"].insert(0, (r["From"][:4], r["To"][:4] or say.text("now")))
        for name, s in seen.items():
            add(n, "person", name, f"{s['office']}, " + ", ".join(a if a == z else f"{a}–{z}" for a, z in s["terms"]), p.people[name].removeprefix(cfg["wiki_url"]) if name in p.people else f"{anchor(s['section'])}-{anchor(name)}")
        seats = p.tables.get("Parliament", [])
        last = {r["Chamber"]: r["From"] for r in seats}
        seats = [r for r in seats if r["From"] == last[r["Chamber"]]]
        for r in seats:
            add(n, "party", r["Party"], f"{say.text('{n} seat' if r['Seats'] == '1' else '{n} seats', n=r['Seats'])}, {say.word('chamber', r['Chamber'])}", f"parliament-{anchor(r['Chamber'])}")
        own = own_names(p)  # so that "Moderaterna" finds the Moderate Party too
        for r in seats:
            for name, _, _ in own.get(r["Party"], []):
                if name != language.bare(party := say.word("party", r["Party"], p.slug)):
                    add(n, "", name, f"{party}, {say.word('chamber', r['Chamber'])}", f"parliament-{anchor(r['Chamber'])}")
        for r in p.tables.get("People", []):
            add(n, language.kind("People", "Group", r), r["Group"], say.word("topic", r["Topic"]) + (f", {say.percent(say.number(r['Share']))}" if r["Share"] else ""), "people")
        for r in p.tables.get("Resources", []):
            add(n, "resource", r["Resource"], say.text("Resource") + (", " + say.text("{share} of the world", share=say.percent(say.number(r["World share"]))) if r["World share"] else ""), "resources-" + anchor(r["Resource"]))
        for r in p.tables.get("Disputed places", []):
            add(n, "place", r["Place"], say.text("Disputed place"), "disputed-places-" + anchor(r["Place"]))
    return {"wiki": cfg["wiki_url"], "files": cfg["files"],
            "pages": [[p.slug, called(p), say.text("Region of {country}", country=names.get(p.meta["country"], "")) if p.kind == "region" else say.text(kinds.get(p.kind, "Page")), p.meta.get("flag", ""), *([p.name] if called(p) != p.name else [])] for p in pages],
            "countries": [p.slug for p in pages if p.kind == "country"], "relations": [p.slug for p in pages if p.kind == "relation"], "facts": facts}


def history(page: Page, cfg: dict) -> str:
    if not cfg["source_url"]:
        return ""
    f = (Path(cfg["source_folder"]) / page.path.relative_to(ROOT)).as_posix()
    base = cfg["source_url"].rstrip("/")
    return f'<p class="more-about"><a href="{esc(base)}/blob/main/{f}">{say.text("Markdown file")}</a> · <a href="{esc(base)}/commits/main/{f}">{say.text("Every change to this page")}</a></p>'


def shell(title: str, inner: str, cfg: dict, at: str = "", slug: str = "") -> str:
    """A whole page. `at` is its address below the wiki's own, the same in both languages; `slug` is for pages where a fact can be flagged."""
    files, other = esc(cfg["files"]), SWEDISH if say.code == "en" else ENGLISH
    there = lambda lang: esc(f"{cfg['root']}{lang.path}{at}")
    script = ("" if say.code == "en" else f'<script src="{files}sv.js" defer></script>') + f'<script src="{files}wiki.js" defer></script>'
    if slug and cfg["inbox_url"]:
        script += f'<script src="{files}flag.js" data-page="{esc(slug)}" data-inbox="{esc(cfg["inbox_url"])}" defer></script>'
    both = "".join(f'<link rel="alternate" hreflang="{x.code}" href="{there(x)}">' for x in (ENGLISH, SWEDISH)) if there(ENGLISH).startswith("https://") else ""
    return f"""<!DOCTYPE html>
<html lang="{say.code}"><head><meta charset="utf-8"><title>{esc(title)} · {esc(cfg['title'])}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="{files}favicon.svg"><link rel="stylesheet" href="{files}wiki.css">{both}{script}</head>
<body><nav><a href="{esc(cfg['map_url'])}"><b>{esc(cfg['title'])}</b> {say.text("Map")}</a><a href="{esc(cfg['wiki_url'])}">{say.text("All pages")}</a><a href="{esc(cfg['wiki_url'])}leaders/">{say.text("Leaders")}</a><a class="lang" href="{there(other)}" lang="{other.code}" hreflang="{other.code}" aria-label="{"Svenska" if other is SWEDISH else "English"}">{other.code.upper()}</a></nav><main>{inner}</main>
<footer>{say.text("Tap {sign} beside a fact to see its source. Borders come from CShapes 2.0 and party seats from the Inter-Parliamentary Union, both under {licence}. This site is free and carries no ads.", sign='<span class="s">i</span>', licence='<a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>')}</footer></body></html>
"""


def last_run() -> str:
    path = ROOT / "review" / "last-run.json"
    return json.loads(path.read_text(encoding="utf-8"))["date"] if path.exists() else ""


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")


def name_by_content(folder: Path) -> dict[str, str]:
    """Give every data file a name that changes with what is in it, such as leaders.1f3a9c02b7.json.

    A new build takes a minute to reach all of the host's servers. With the same names in every build,
    a page opened in that minute could mix old and new files. index.json keeps its name and lists the others."""
    found = {}
    for path in sorted(folder.rglob("*.json")):
        mark = hashlib.sha256(path.read_bytes()).hexdigest()[:10]
        found[path.relative_to(folder).with_suffix("").as_posix()] = mark
        path.rename(path.with_suffix(f".{mark}.json"))
    return found


def build(dist: Path = DIST, pages: list[Page] | None = None, view: Path = VIEW) -> None:
    cfg = json.loads((view / "config.json").read_text())
    # the job that puts the site online knows the addresses, and whether there is an inbox
    cfg |= {k: os.environ[e] for k, e in (("map_url", "WORLDVIZ_MAP_URL"), ("wiki_url", "WORLDVIZ_WIKI_URL"), ("inbox_url", "WORLDVIZ_INBOX_URL")) if e in os.environ}
    apart = cfg["wiki_url"].startswith("https://")  # the wiki has an address of its own, and dist/wiki is a website by itself
    cfg["files"] = "/" if apart else cfg["wiki_url"]  # where a wiki page finds its style, flags and icon
    pages = pages or load_all()
    shutil.rmtree(dist, ignore_errors=True)
    cfg["root"] = cfg["wiki_url"]  # of the wiki in every language
    shutil.copytree(view, dist, ignore=shutil.ignore_patterns("wiki.css", "wiki.js", "flag.js", "config.json", "sv.json"))
    shutil.copytree(DATA / "borders", dist / "data", ignore=shutil.ignore_patterns("*.md"))

    states, regions, pairs = ([p for p in pages if p.kind in k] for k in (("country", "territory"), ("region",), ("relation",)))
    shown = ("name", "map", "from", "to", "country", "flag", "state_title", "government_title")
    places = lambda ps: {p.slug: {k: p.meta[k] for k in shown if p.meta.get(k)} | ({"territory": 1} if p.kind == "territory" else {})
                         | ({"own": [[n, code] for n, code, _, _ in place_names(p, named)], "ownSrc": [list(dict.fromkeys(i for x in named for i in x["src"])), sources(p, named)]} if (named := rows(p, "Names")) else {}) for p in ps}
    disputed = next(p for p in pages if p.slug == "disputed")
    index_data = {
        "built": date.today().isoformat(), "updated": last_run(), "version": os.environ.get("WORLDVIZ_VERSION", ""), "wiki": cfg["wiki_url"], "title": cfg["title"], "inbox": cfg["inbox_url"],
        "key": [k["map"] for k in key_countries()], "countries": places(states), "regions": places(regions),
        "relations": {p.slug: p.name for p in pairs},
        "disputed": (d := rows(disputed, "Disputed places")), "disputedSources": sources(disputed, d),
    }
    every = states + regions
    who = leaders(every)
    by_page: dict[str, dict[str, dict]] = {}  # {page: {name on that page: leader}}
    for l in who:
        for slug, called in l["called"]:
            by_page.setdefault(slug, {})[called] = l
    everyone = {}
    for p in every:
        o = {**office_rows(p), "won": rows(p, "Presidential elections"), "votes": votes(p), "party": rows(p, "Leaders' parties"), "stands": rows(p, "Party positions"),
             **({"governed": rows(p, "Governed by")} if p.kind == "territory" else {})}
        mine = {r["party"] for r in o["party"]}
        everyone[p.slug] = {**o, "own": {n: v for n, v in own_names(p).items() if n in mine}, "src": sources(p, [*(r for rs in o.values() for r in rs), *behind_names(p, mine)]),
                            "people": {n: [l["slug"], *([l["photo"]["picture"], credit(l["photo"])] if l["photo"] else [])] for n, l in by_page.get(p.slug, {}).items()}}
    write(dist / "data/leaders.json", everyone)
    write(dist / "data/parties.json", {p.slug: {"rows": r, "own": {n: v for n, v in own_names(p).items() if n in mine}, "src": sources(p, r + behind_names(p, mine))}
                                       for p in every if (r := rows(p, "Parliament")) for mine in [{x["party"] for x in r}]})
    for section, name in (("Resources", "resources"), ("Upcoming elections", "elections"), ("People", "groups"), ("Trade", "trade"), ("Memberships", "alliances"), ("Basics", "basics")):
        write(dist / f"data/{name}.json", {p.slug: {"rows": r, "src": sources(p, r)} for p in every if (r := rows(p, section))})
    own = by_hand(every)
    write(dist / "data/economy.json", series(lambda n: n not in PEOPLE and not n.startswith(("energy-", "electricity-", "military-")), own))
    write(dist / "data/energy.json", series(lambda n: n.startswith(("energy-", "electricity-")), own))
    write(dist / "data/people.json", series(lambda n: n in PEOPLE, own))
    defence = series(lambda n: n.startswith("military-"), own)
    for p in every:  # soldiers have one figure, sometimes a range: the map colours by its lower end
        for r in rows(p, "Defence"):
            if r["fact"] == "Active armed forces":
                defence.setdefault(p.slug, {})["army"] = {"rows": [[int(r["year"][:4]), int(r["value"].split("-")[0])]], "text": r["value"], "ref": r["src"], "src": sources(p, [r])}
    write(dist / "data/defence.json", defence)
    names = json.loads((dist / "data/names.json").read_text(encoding="utf-8"))  # of the shapes on the map
    write(dist / "data/sv.json", language.for_map(SWEDISH, [*every, disputed], [*(n["n"] for n in names.values()), *(x[0] for n in names.values() for x in n.get("past", []))]))
    write(dist / "data/index.json", {**index_data, "files": name_by_content(dist / "data")})

    wiki = dist / "wiki"
    for lang in (ENGLISH, SWEDISH):
        write_wiki(wiki, lang, pages, who, by_page, cfg)
    for f in ("wiki.css", "wiki.js", "flag.js", "favicon.svg"):
        shutil.copy(view / f, wiki / f)
    texts = json.loads((view / "sv.json").read_text(encoding="utf-8")) if (view / "sv.json").exists() else {}
    for folder in (dist, wiki):
        write(folder / "sv.js", f"globalThis.SV = {json.dumps(texts, ensure_ascii=False)};\n")
    start = (dist / "index.html").read_text(encoding="utf-8")
    write(dist / "index.html", with_languages(start, cfg))
    write(dist / "sv/index.html", in_swedish(with_languages(start, cfg), texts))
    if (people.HOME / "photos").is_dir():
        for folder in (dist, wiki):
            shutil.copytree(people.HOME / "photos", folder / "photos")
    for d in ("flags", "fonts"):
        if (view / d).is_dir():
            shutil.copytree(view / d, wiki / d)
    lost = shell("Not found", "<h1>There is no such page</h1><p>Try the map, or the list of all pages.</p>", cfg)
    write(dist / "404.html", lost)
    if apart:
        write(wiki / "404.html", lost)
        shutil.copy(view / "_headers", wiki / "_headers")
        for f in ("wiki.css", "wiki.js"):  # for the map's own 404 page, which is in English
            shutil.copy(view / f, dist / f)
        shutil.copy(wiki / "pages.json", dist / "pages.json")
        write(dist / ".assetsignore", "wiki\n")  # the map's website leaves the wiki out
        write(dist / "_redirects", f"/wiki {cfg['wiki_url']} 301\n/wiki/* {cfg['wiki_url']}:splat 301\n")


def write_wiki(wiki: Path, lang: language.English, pages: list[Page], who: list[dict], by_page: dict, cfg: dict) -> None:
    """Every wiki page in one language. English is at the top and Swedish in sv/, with the same addresses below that."""
    global say
    say = lang
    cfg = cfg | {"wiki_url": cfg["root"] + lang.path, "map_url": cfg["map_url"] + lang.path}
    states, regions, pairs, other = ([p for p in pages if p.kind in k] for k in (("country", "territory"), ("region",), ("relation",), ("other",)))
    home = wiki / lang.path
    try:
        for p in states + regions:
            p.people = {n: f"{cfg['wiki_url']}leaders/{l['slug']}/" for n, l in by_page.get(p.slug, {}).items()}
        for l in who:
            write(home / "leaders" / l["slug"] / "index.html", shell(leader_name(l), leader_page(l, cfg), cfg, f"leaders/{l['slug']}/"))
        write(home / "leaders" / "index.html", shell(say.text("Leaders today"), leaders_now(states, by_page, cfg), cfg, "leaders/"))
        for p in pages:
            write(home / p.slug / "index.html", shell(called(p), article(p, cfg, states, regions), cfg, f"{p.slug}/", p.slug))
        write(home / "index.html", shell("Wiki", front(states, regions, pairs, other, cfg), cfg))
        write(home / "pages.json", index([*states, *regions, *pairs, *other], cfg))
    finally:
        say = ENGLISH


def with_languages(text: str, cfg: dict) -> str:
    """The map's page, telling search engines that it exists in two languages."""
    if not cfg["map_url"].startswith("https://"):
        return text
    return text.replace("</title>", "</title>" + "".join(f'<link rel="alternate" hreflang="{x.code}" href="{esc(cfg["map_url"] + x.path)}">' for x in (ENGLISH, SWEDISH)), 1)


def in_swedish(text: str, words: dict[str, str]) -> str:
    """The map's page in Swedish, one folder down. Its texts come from the website's sv.json."""
    head, mark, rest = text.partition("</style>")
    said = lambda m: m[1] + esc(words.get(html.unescape(m[2]), html.unescape(m[2]))) + m[3]
    rest = re.sub(r'(aria-label=")([^"]+)(")', said, re.sub(r"(>)([^<>]*[^<>\s][^<>]*)(<)", said, rest))
    head = re.sub(r'(name="description" content=")([^"]+)(")', said, head).replace('<html lang="en">', '<html lang="sv" data-up="../">').replace("url(fonts/", "url(../fonts/")
    rest = re.sub(r'((?:src|href)=")(?=(?:lib|data|fonts|app\.js)\b)', r"\1../", rest).replace('<script src="../app.js">', '<script src="../sv.js"></script><script src="../app.js">')
    return head + mark + rest.replace('href="sv/" hreflang="sv" lang="sv" aria-label="Svenska">SV<', 'href="../" hreflang="en" lang="en" aria-label="English">EN<')


def picture(page: Page, cfg: dict) -> str:
    return f'<img class="flag" src="{esc(cfg["files"])}flags/{esc(page.meta["flag"])}.svg" alt="{say.text("Flag of {country}", country=esc(called(page)))}">' if page.meta.get("flag") else ""
