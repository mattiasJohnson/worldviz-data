"""Heads of state and government from Wikidata (CC0).

Anyone can edit Wikidata, so this feed distrusts it: names come from the English
Wikipedia article title rather than the label, odd names are refused, and
`review` holds back every change of a current leader for a person to approve.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date

from ..check import before
from ..merge import STILL_FRESH, merge
from ..model import ROOT, Ref
from ..net import get_json

SECTIONS = {"P35": ("Head of state", "state_title"), "P6": ("Head of government", "government_title")}
OFFICE = {"P35": "state_office", "P6": "government_office"}
ODD = re.compile(r"\d|[<>{}|\[\]]|https?:|\b(is|was|are|dead|killed|gay|lol|fake|idiot|stupid)\b", re.I)


API = "https://www.wikidata.org/w/api.php?action=wbgetentities&format=json&props=labels%7Csitelinks&languages=en&sitefilter=enwiki&ids="
LISTS = ROOT / "cache" / "wikidata-offices.json"
KNOWN = ROOT / "cache" / "wikidata-names.json"  # {item: [English Wikipedia title, label]}


def write(path, what: dict) -> None:
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(what, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")


def claims_of(items: list[str]) -> dict[str, dict]:
    out = {}
    for q in items:
        found = get_json(f"https://www.wikidata.org/wiki/Special:EntityData/{q}.json", tries=8)["entities"]
        out[q] = next(iter(found.values())).get("claims", {})  # a merged item comes back under its new number
    return out


def terms(claims: list[dict]) -> list[dict]:
    """Statements that name a person, with their dates."""
    out = []
    for c in claims:
        target = c["mainsnak"].get("datavalue", {}).get("value", {}).get("id")
        if c["rank"] == "deprecated" or not target:
            continue
        b = {"who": target}
        for prop, key, prec in (("P580", "start", "sp"), ("P582", "end", "ep")):
            v = c.get("qualifiers", {}).get(prop, [{}])[0].get("datavalue", {}).get("value")
            if v:
                b[key], b[prec] = v["time"].lstrip("+"), str(v["precision"])
        out.append(b)
    return out


HELD = """SELECT ?o ?p ?s ?sp ?e ?ep WHERE {
  VALUES ?o { %s }
  ?p p:P39 ?t. ?t ps:P39 ?o; pqv:P580 [wikibase:timeValue ?s; wikibase:timePrecision ?sp].
  MINUS { ?t wikibase:rank wikibase:DeprecatedRank }
  OPTIONAL { ?t pqv:P582 [wikibase:timeValue ?e; wikibase:timePrecision ?ep] }
}"""


def held(offices: list[str], today: str) -> tuple[dict[str, list[dict]], str]:
    """Everyone who has held these offices, and the day that was asked.

    The query service is often too busy to answer. These lists are history, so the last answer is then used, under its own date.
    """
    if not offices:
        return {}, today
    kept = json.loads(LISTS.read_text(encoding="utf-8")) if LISTS.exists() else {"asked": "", "offices": {}}
    if kept["asked"] == today and set(offices) <= kept["offices"].keys():
        return kept["offices"], today
    try:
        query = HELD % " ".join("wd:" + o for o in offices)
        answer = get_json("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(query))["results"]["bindings"]
    except (OSError, ValueError):
        if set(offices) <= kept["offices"].keys():
            return kept["offices"], kept["asked"]
        raise
    out: dict[str, list[dict]] = {o: [] for o in offices}
    for b in answer:
        v = {k: x["value"] for k, x in b.items()}
        row = {"who": v["p"].rsplit("/", 1)[1], "start": v["s"], "sp": v["sp"]}
        if v.get("e"):
            row |= {"end": v["e"], "ep": v["ep"]}
        out[v["o"].rsplit("/", 1)[1]].append(row)
    for found in out.values():
        found.sort(key=lambda r: (r["start"], r["who"]))
    if out == kept["offices"] and kept["asked"] and (date.fromisoformat(today) - date.fromisoformat(kept["asked"])).days < STILL_FRESH:
        return out, kept["asked"]  # no news, so nothing to write down
    write(LISTS, {"asked": today, "offices": out})
    return out, today


def list_url(offices: list[str]) -> str:
    """A link that shows the reader the same list."""
    q = "SELECT ?personLabel ?from ?to WHERE { VALUES ?office { %s } ?person p:P39 ?t. ?t ps:P39 ?office; pq:P580 ?from. OPTIONAL { ?t pq:P582 ?to } SERVICE wikibase:label { bd:serviceParam wikibase:language \"en\" } } ORDER BY ?from" % " ".join("wd:" + o for o in offices)
    return "https://query.wikidata.org/#" + urllib.parse.quote(q, safe="")


def names(people: set[str]) -> dict[str, dict]:
    """What each person is called.

    Wikidata allows few requests a minute here, so names are asked for once and kept, also when a run is cut short.
    """
    known = json.loads(KNOWN.read_text(encoding="utf-8")) if KNOWN.exists() else {}
    new = sorted(people - known.keys())
    for i in range(0, len(new), 50):
        found = get_json(API + "%7C".join(new[i:i + 50]), tries=8)["entities"]
        for q, e in found.items():
            known[q] = [e.get("sitelinks", {}).get("enwiki", {}).get("title"), e.get("labels", {}).get("en", {}).get("value")]
        write(KNOWN, dict(sorted(known.items())))
    return {q: dict(zip(("title", "label"), known[q])) for q in people if q in known}


def day(value: str | None, precision: str | None) -> str:
    """A date only as exact as Wikidata says it is; vaguer than a year counts as missing."""
    n = {"9": 4, "10": 7, "11": 10}.get(precision or "", 0)
    return value[:n] if value and n and not value.startswith("-") else ""


def name(b: dict, country: str = "") -> str | None:
    n = re.sub(r" \([^)]*\)$", "", b.get("title") or b.get("label") or "")
    n = re.sub(r", \d+(st|nd|rd|th) .*$", "", n)  # "William Slim, 1st Viscount Slim"
    n = re.sub(rf" of (the )?{re.escape(country)}$", "", n) if country else n  # "Philippe of Belgium", on Belgium's own page
    return n if n and len(n.split()) <= 7 and not ODD.search(n) else None


def tidy(found: list[dict], page, notes: list[str], where: str) -> list[dict]:
    left_out = [x.strip() for x in page.meta.get("leave_out", "").split(";")]  # such as a government in exile while another ruled
    first, last = page.meta["from"], page.meta.get("to") or "9999"
    rows = {}
    for b in found:
        a, z, n = day(b.get("start"), b.get("sp")), day(b.get("end"), b.get("ep")), name(b, page.name)
        if (z and z <= first) or (a and a >= last):
            continue
        if n in left_out:
            continue
        if not n or not a:
            notes.append(f"{page.name}, {where}: Wikidata's entry for {b.get('title') or b.get('label') or 'someone'} has {'no start date' if n else 'an unusable name'}, so it was left out")
            continue
        if z and before(z, a):
            notes.append(f"{page.name}, {where}: Wikidata's entry for {n} ends before it starts, so it was left out")
            continue
        old = rows.get((n, a))
        if not old or (z and not old["To"]):
            rows[n, a] = {"Name": n, "From": a, "To": z}
    for n, a in list(rows):  # the same start written twice, once less exactly
        if any(m == n and b != a and b.startswith(a) for m, b in rows):
            del rows[n, a]
    out = []
    for r in sorted(rows.values(), key=lambda r: (r["From"], r["To"] or "9999")):
        if out and not out[-1]["To"]:
            notes.append(f"{page.name}, {where}: Wikidata has no end date for {out[-1]['Name']}, who was followed by {r['Name']}, so that entry was left out")
            out.pop()
        out.append(r)
    return out


def fills_a_gap(new: dict, rows: list[dict]) -> bool:
    """Whether this term falls where the country's own list names nobody, give or take a month and no more than half of a short term."""
    def number(d: str) -> int:
        return date.fromisoformat((d or "9999") + {4: "-01-01", 7: "-01"}.get(len(d or "9999"), "")).toordinal()
    a, z = number(new["From"]), number(new["To"])
    return bool(new["To"]) and z > a and all(min(z, number(r["To"])) - max(a, number(r["From"])) <= min(31, (z - a) // 2) for r in rows)


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    pages = [p for p in pages if p.meta.get("wikidata")]
    office = {(p.slug, prop): p.meta.get(key, "").split() for p in pages for prop, key in OFFICE.items()}
    earlier, asked = held(sorted({o for found in office.values() for o in found}), today)
    claims = claims_of(sorted({p.meta["wikidata"] for p in pages}))
    current = {(p.slug, prop): terms(claims[p.meta["wikidata"]].get(prop, [])) for p in pages for prop in SECTIONS}
    for p in pages:
        if p.meta.get("one_office"):  # the same person is head of state and of government, and Wikidata lists them once
            state, government = current[p.slug, "P35"], current[p.slug, "P6"]
            if p.meta["one_office"] == "yes":  # a prime minister who does not lead the government can be in the second list, so it counts only when it has everyone in the first
                current[p.slug, "P35"] = current[p.slug, "P6"] = government if {b["who"] for b in state} <= {b["who"] for b in government} else state
    who = names({b["who"] for found in [*current.values(), *earlier.values()] for b in found if not b.get("end") or b["end"] > min(p.meta["from"] for p in pages)})
    full = lambda found: [{**who[b["who"]], **b} for b in found if b["who"] in who]
    for page in pages:
        joined = page.meta.get("one_office", "yes").replace("yes", "")  # the day the head of state took over the government
        for prop, (section, title) in SECTIONS.items():
            if section in page.meta.get("by_hand", "").split("; "):  # an office held by several people at once
                continue
            rows = tidy(full(current[page.slug, prop]), page, notes, section)
            refs = [Ref(f"wikidata-{prop.lower()}", f"Wikidata: {page.name}, {section.lower()}", f"https://www.wikidata.org/wiki/{page.meta['wikidata']}#{prop}", "", today, "feed:wikidata")]
            for r in rows:
                r["Ref"] = f"[^{refs[0].id}]"
            # Older holders are often recorded only on the people themselves.
            if items := office[page.slug, prop]:
                ref = Ref(f"wikidata-{prop.lower()}-earlier", f"Wikidata: people who held this office ({page.meta.get(title, section)})", list_url(items), "", asked, "feed:wikidata")
                since = rows[0]["From"] if rows else "9999"
                listed = tidy(full([b for o in items for b in earlier[o]]), page, [], section)
                early = [r for r in listed if r["From"] < since]
                if early:
                    if rows and (not early[-1]["To"] or early[-1]["To"] > since):
                        early[-1]["To"] = since
                    if rows and early[-1]["Name"] == rows[0]["Name"] and early[-1]["To"] == since:  # one term, dated differently in two places
                        early.pop()
                early += [r for r in listed if r["From"] >= since and fills_a_gap(r, rows)]
                if early:
                    rows = sorted([{**r, "Ref": f"[^{ref.id}]"} for r in early] + rows, key=lambda r: r["From"])
                    refs.append(ref)
            for r in rows:
                r["Office"] = page.meta.get(title, "")
            if joined and prop == "P35":
                president, sources = [dict(r) for r in rows if not r["To"] or r["To"] > joined], refs
            elif joined:
                rows = [{**r, "To": min(r["To"] or joined, joined)} for r in rows if r["From"] < joined] + [{**r, "From": max(r["From"], joined)} for r in president]
                refs = refs + sources
            notes += merge(page, section, "wikidata", rows, refs)
    return notes
