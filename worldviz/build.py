"""Turns the wiki and the data files into the website in dist/."""
from __future__ import annotations

import csv
import html
import json
import os
import re
import shutil
from datetime import date
from pathlib import Path

from .model import DATA, DELEGATES, ROOT, TABLES, Page, cells, key_countries, load_all, refs_in

# The website's own files live in a repository of their own, which normally sits beside this one.
VIEW = Path(os.environ.get("WORLDVIZ_VIEW") or next((p for n in ("WorldViz", "worldviz") if (p := ROOT.parent / n / "view").is_dir()), ROOT.parent / "WorldViz" / "view"))
DIST = Path(os.environ.get("WORLDVIZ_DIST") or VIEW.parent / "dist")
PEOPLE = ("population", "over-65", "under-15", "fertility", "life-expectancy")  # series for the People view; energy-* is Energy, the rest economy
SHOWN = {"Real power": "real", "Head of state": "state", "Head of government": "gov"}
esc = lambda s: html.escape(str(s), quote=True)

DAY = re.compile(r"\d{4}(-\d\d){0,2}")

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


def series(wanted) -> dict:
    """{page: {series: values}} for the files whose name `wanted` accepts."""
    out: dict = {}
    for path in sorted((DATA / "series").glob("*.csv")):
        if not wanted(path.stem):
            continue
        with path.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                s = out.setdefault(r["country"], {}).setdefault(path.stem, {"source": r["source"], "retrieved": r["retrieved"], "rows": []})
                s["rows"].append([int(r["year"]), float(r["value"])])
    for c in out.values():
        for s in c.values():
            s["rows"].sort()
    return out


# ---- wiki pages as HTML

def inline(text: str, numbers: dict) -> str:
    s = esc(text)
    s = re.sub(r"\[\^([a-z0-9-]+)\]", lambda m: f'<sup><a href="#src-{m[1]}">[{numbers.get(m[1], "?")}]</a></sup>', s)
    s = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+|/[^)\s]*|[a-z0-9./_-]+)\)", r'<a href="\2">\1</a>', s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", s)
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", s)


def body(page: Page) -> str:
    numbers = {i: n for n, i in enumerate(page.refs, 1)}
    lines, out, para, items, section = page.lines, [], [], [], None
    start = lines.index("---", 1) + 1 if lines[0] == "---" else 0

    def flush():
        if para:
            out.append(f"<p>{inline(' '.join(para), numbers)}</p>")
            para.clear()
        if items:
            out.append("<ul>" + "".join(f"<li>{inline(i, numbers)}</li>" for i in items) + "</ul>")
            items.clear()

    i = start
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("[^"):
            pass
        elif m := re.match(r"(#{1,4}) (.*)", ln):
            flush()
            section = m[2].strip()
            out.append(f"<h{len(m[1])}>{inline(m[2], numbers)}</h{len(m[1])}>")
        elif ln.startswith("|"):
            flush()
            head, i = cells(ln), i + 2
            trs = []
            while i < len(lines) and lines[i].startswith("|"):
                vals = cells(lines[i])
                wait = ""
                if section in TABLES and not trusted(page, dict(zip(head, vals))):
                    wait = ' class="wait"'
                shown = [f"{int(v):,}" if h in ("Value", "Seats") and v.isdigit() else v for h, v in zip(head, vals)]
                trs.append(f"<tr{wait}>" + "".join(f"<td{' class=d' if DAY.fullmatch(v) else ''}>{inline(v, numbers)}</td>" for v in shown) + "</tr>")
                i += 1
            out.append('<div class="scroll"><table><thead><tr>' + "".join(f"<th>{esc(h)}</th>" for h in head)
                       + "</tr></thead><tbody>" + "".join(trs) + "</tbody></table></div>")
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
    if page.refs:
        out.append('<h2>Sources</h2><ol class="src">')
        for r in page.refs.values():
            quote = f"<q>{esc(r.quote)}</q>" if r.quote else ""
            state = f"Checked {esc(r.checked)} by {esc(r.by)}." if r.checked else "<b>Waiting for its second check, so not on the map.</b>"
            out.append(f'<li id="src-{esc(r.id)}"><a href="{esc(r.url)}">{esc(r.title)}</a> {quote} <small>{state}</small></li>')
        out.append("</ol>")
    return "\n".join(out)


def history(page: Page, cfg: dict) -> str:
    if not cfg["source_url"]:
        return ""
    f = (Path(cfg["source_folder"]) / page.path.relative_to(ROOT)).as_posix()
    base = cfg["source_url"].rstrip("/")
    return f'<p><a href="{esc(base)}/blob/main/{f}">Markdown file</a> · <a href="{esc(base)}/commits/main/{f}">Every change to this page</a></p>'


def shell(title: str, inner: str, cfg: dict, slug: str = "") -> str:
    script = f'<script src="{esc(cfg["files"])}wiki.js" data-page="{esc(slug)}" data-inbox="{esc(cfg["inbox_url"])}" defer></script>' if slug and cfg["inbox_url"] else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>{esc(title)} · {esc(cfg['title'])}</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="icon" href="{esc(cfg['files'])}favicon.svg"><link rel="stylesheet" href="{esc(cfg['files'])}wiki.css">{script}</head>
<body><nav><a href="{esc(cfg['map_url'])}"><b>{esc(cfg['title'])}</b> map</a><a href="{esc(cfg['wiki_url'])}">All pages</a></nav><main>{inner}</main>
<footer>Facts carry their own sources. Borders come from CShapes 2.0 and party seats from the Inter-Parliamentary Union, both under
<a href="https://creativecommons.org/licenses/by-nc-sa/4.0/">CC BY-NC-SA 4.0</a>. This site is free and carries no ads.</footer></body></html>
"""


def last_run() -> str:
    path = ROOT / "review" / "last-run.json"
    return json.loads(path.read_text(encoding="utf-8"))["date"] if path.exists() else ""


def write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")


def build(dist: Path = DIST, pages: list[Page] | None = None, view: Path = VIEW) -> None:
    cfg = json.loads((view / "config.json").read_text())
    # the job that puts the site online knows the addresses, and whether there is an inbox
    cfg |= {k: os.environ[e] for k, e in (("map_url", "WORLDVIZ_MAP_URL"), ("wiki_url", "WORLDVIZ_WIKI_URL"), ("inbox_url", "WORLDVIZ_INBOX_URL")) if e in os.environ}
    apart = cfg["wiki_url"].startswith("https://")  # the wiki has an address of its own, and dist/wiki is a website by itself
    cfg["files"] = "/" if apart else cfg["wiki_url"]  # where a wiki page finds its style, flags and icon
    pages = pages or load_all()
    shutil.rmtree(dist, ignore_errors=True)
    shutil.copytree(view, dist, ignore=shutil.ignore_patterns("wiki.css", "wiki.js", "config.json"))
    shutil.copytree(DATA / "borders", dist / "data", ignore=shutil.ignore_patterns("*.md"))

    states, regions, pairs = ([p for p in pages if p.kind == k] for k in ("country", "region", "relation"))
    shown = ("name", "map", "from", "to", "country", "flag", "state_title", "government_title")
    places = lambda ps: {p.slug: {k: p.meta[k] for k in shown if p.meta.get(k)} for p in ps}
    disputed = next(p for p in pages if p.slug == "disputed")
    write(dist / "data/index.json", {
        "built": date.today().isoformat(), "updated": last_run(), "version": os.environ.get("WORLDVIZ_VERSION", ""), "wiki": cfg["wiki_url"], "title": cfg["title"], "inbox": cfg["inbox_url"],
        "key": [k["map"] for k in key_countries()], "countries": places(states), "regions": places(regions),
        "relations": {p.slug: p.name for p in pairs},
        "disputed": (d := rows(disputed, "Disputed places")), "disputedSources": sources(disputed, d),
    })
    every = states + regions
    write(dist / "data/leaders.json", {p.slug: {**(o := office_rows(p)), "src": sources(p, [r for rs in o.values() for r in rs])} for p in every})
    for section, name in (("Parliament", "parties"), ("Resources", "resources"), ("Upcoming elections", "elections"), ("People", "groups"), ("Trade", "trade")):
        write(dist / f"data/{name}.json", {p.slug: {"rows": r, "src": sources(p, r)} for p in every if (r := rows(p, section))})
    write(dist / "data/economy.json", series(lambda n: n not in PEOPLE and not n.startswith(("energy-", "electricity-"))))
    write(dist / "data/energy.json", series(lambda n: n.startswith(("energy-", "electricity-"))))
    write(dist / "data/people.json", series(lambda n: n in PEOPLE))

    wiki = dist / "wiki"
    for p in pages:
        write(wiki / p.slug / "index.html", shell(p.name, picture(p, cfg) + body(p) + history(p, cfg), cfg, p.slug))
    group = lambda title, ps: f"<h2>{title}</h2><ul>" + "".join(f'<li><a href="{esc(cfg["wiki_url"])}{p.slug}/">{esc(p.name)}</a></li>' for p in ps) + "</ul>" if ps else ""
    write(wiki / "index.html", shell("Wiki", "<h1>Wiki</h1><p>Every page is a text file with sourced tables. The map reads the same tables.</p>"
          + group("Countries", states) + group("Regions", regions) + group("Relations between countries", pairs) + group("Other", [disputed]), cfg))
    write(wiki / "pages.json", {"wiki": cfg["wiki_url"], "countries": {p.slug: p.name for p in states}, "relations": {p.slug: p.name for p in pairs}})
    for f in ("wiki.css", "wiki.js", "favicon.svg"):
        shutil.copy(view / f, wiki / f)
    shutil.copytree(view / "flags", wiki / "flags")
    lost = shell("Not found", "<h1>There is no such page</h1><p>Try the map, or the list of all pages.</p>", cfg)
    write(dist / "404.html", lost)
    if apart:
        write(wiki / "404.html", lost)
        shutil.copy(view / "_headers", wiki / "_headers")
        shutil.copy(view / "wiki.css", dist / "wiki.css")  # for the map's own 404 page
        write(dist / ".assetsignore", "wiki\n")  # the map's website leaves the wiki out
        write(dist / "_redirects", f"/wiki {cfg['wiki_url']} 301\n/wiki/* {cfg['wiki_url']}:splat 301\n")


def picture(page: Page, cfg: dict) -> str:
    return f'<img class="flag" src="{esc(cfg["files"])}flags/{esc(page.meta["flag"])}.svg" alt="Flag of {esc(page.name)}">' if page.meta.get("flag") else ""
