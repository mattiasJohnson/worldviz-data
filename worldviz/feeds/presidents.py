"""Who won each presidential election, from Wikidata (CC0).

Wikidata lists winners, but also vice presidents and rounds that decided nothing. So an election counts
only when its winner is in the page's own list of heads of state, and held the office on that day or
took it within the next year or so.
"""
from __future__ import annotations

import json
import urllib.parse
from datetime import date

from ..merge import STILL_FRESH, merge
from ..model import ROOT, Page, Ref
from ..net import get_json
from .wikidata import KNOWN, day, name

LIST = ROOT / "cache" / "wikidata-elections.json"
SOON = 400  # days between an election and the first day in office
SAME = 70   # days within which two rounds are one election
ASK = """SELECT DISTINCT ?c ?e ?d ?dp ?w WHERE {
  VALUES ?c { %s }
  ?cls wdt:P279* wd:Q858439. ?e wdt:P31 ?cls; wdt:P991 ?w; wdt:P17 ?c.
  ?e p:P585/psv:P585 [wikibase:timeValue ?d; wikibase:timePrecision ?dp].
}"""


def link(country: str) -> str:
    """A link that shows the reader the same list, for one country."""
    q = ("SELECT ?date ?electionLabel ?winnerLabel WHERE { ?election wdt:P31/wdt:P279* wd:Q858439; wdt:P17 wd:%s; wdt:P991 ?winner; wdt:P585 ?date. "
         'SERVICE wikibase:label { bd:serviceParam wikibase:language "en" } } ORDER BY DESC(?date)' % country)
    return "https://query.wikidata.org/#" + urllib.parse.quote(q, safe="")


def asked(countries: list[str], today: str) -> tuple[dict[str, list[list[str]]], str]:
    """{country: [[day, winner]]}, and the day that was asked. When the service is too busy, the last answer is used under its own date."""
    kept = json.loads(LIST.read_text(encoding="utf-8")) if LIST.exists() else {"asked": "", "won": {}}
    try:
        answer = get_json("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(ASK % " ".join("wd:" + c for c in countries)))["results"]["bindings"]
    except (OSError, ValueError):
        if kept["won"]:
            return kept["won"], kept["asked"]
        raise
    out: dict[str, set] = {c: set() for c in countries}
    for b in answer:
        d = day(b["d"]["value"], b["dp"]["value"])
        if len(d) == 10:
            out[b["c"]["value"].rsplit("/", 1)[1]].add((d, b["w"]["value"].rsplit("/", 1)[1]))
    won = {**kept["won"], **{c: [list(x) for x in sorted(found)] for c, found in out.items()}}
    if won == kept["won"] and (date.fromisoformat(today) - date.fromisoformat(kept["asked"])).days < STILL_FRESH:
        return won, kept["asked"]
    LIST.write_text(json.dumps({"asked": today, "won": won}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return won, today


def days(a: str, b: str) -> int:
    whole = lambda d: date.fromisoformat(d + {4: "-01-01", 7: "-01"}.get(len(d), ""))
    return (whole(b) - whole(a)).days


def winners(page: Page, found: list[tuple[str, str]], notes: list[str]) -> list[dict]:
    """`found` holds [day, name] of everyone Wikidata calls a winner."""
    terms = page.tables.get("Head of state", [])
    real = sorted({(d, n) for d, n in found for t in terms if t["Name"] == n and d >= page.meta["from"]
                   and (0 <= days(d, t["From"]) <= SOON or t["From"] <= d and (not t["To"] or t["To"] > d))})
    out = []
    for n, (d, who) in enumerate(real):
        if any(x == d and other != who for x, other in real):
            notes.append(f"{page.name}, Presidential elections: Wikidata names two winners on {d}, among them {who}, so that was left out")
            continue
        # a first round, or an election that was held again: the later one put this person in office
        if any(w == who and d < x and not any(t["Name"] == who and t["From"] <= x and (not t["To"] or t["To"] > d) for t in terms) for x, w in real[n + 1:]):
            continue
        # two rounds for somebody who already held the office
        if any(w == who and d < x and days(d, x) <= SAME for x, w in real):
            continue
        out.append({"Date": d, "Winner": who})
    return out


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    pages = [p for p in pages if p.kind == "country" and p.meta.get("wikidata")]
    if not pages:
        return notes
    found, on = asked(sorted({p.meta["wikidata"] for p in pages}), today)
    known = json.loads(KNOWN.read_text(encoding="utf-8")) if KNOWN.exists() else {}
    for page in pages:
        if page.meta["wikidata"] not in found:
            notes.append(f"{page.name}, Presidential elections: not asked yet, because Wikidata was too busy")
            continue
        called = [(d, name(dict(zip(("title", "label"), known[w])), page.name)) for d, w in found[page.meta["wikidata"]] if w in known]
        rows = [{**r, "Ref": "[^wikidata-elections]"} for r in winners(page, [(d, n) for d, n in called if n], notes)]
        # an agent or a person already wrote this election down, perhaps under another day of the same vote
        ours = [r for r in page.tables.get("Presidential elections", []) if not r["By"].startswith("feed:")]
        rows = [r for r in rows if not any(r["Winner"] == o["Winner"] and r["Date"] != o["Date"] and abs(days(r["Date"], o["Date"])) <= SAME for o in ours)]
        notes += merge(page, "Presidential elections", "presidents", rows, [Ref("wikidata-elections", f"Wikidata: presidential elections, {page.name}", link(page.meta["wikidata"]), "", on, "feed:presidents")])
    return notes
