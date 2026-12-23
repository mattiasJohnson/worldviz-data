"""Which party each leader belonged to while in office, from Wikidata (CC0).

Where Wikidata names two parties for the same time and does not say which one counts, neither is used.
Where a party stands, left or right, is not taken from here: Wikidata often gives no source for it.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from datetime import date

from ..check import before
from ..merge import STILL_FRESH, merge
from ..model import DELEGATES, ROOT, Page, Ref
from ..net import get_json
from .wikidata import KNOWN, ODD, day, name, names

LIST = ROOT / "cache" / "wikidata-parties.json"
OFFICES = ("Head of state", "Head of government", "Real power")
NONE = "Q327591"  # "independent politician"
ASK = """SELECT ?w ?p ?r ?s ?sp ?e ?ep ?g ?gp WHERE {
  VALUES ?w { %s }
  ?w p:P102 ?m. ?m ps:P102 ?p; wikibase:rank ?r. FILTER(?r != wikibase:DeprecatedRank && isIRI(?p))
  OPTIONAL { ?m pqv:P580 [wikibase:timeValue ?s; wikibase:timePrecision ?sp] }
  OPTIONAL { ?m pqv:P582 [wikibase:timeValue ?e; wikibase:timePrecision ?ep] }
  OPTIONAL { ?p p:P576/psv:P576 [wikibase:timeValue ?g; wikibase:timePrecision ?gp] }
}"""


def asked(people: list[str], today: str) -> tuple[dict[str, list[dict]], str]:
    """{person: [{party, from, to, best}]}, and the day that was asked. When the service is too busy, the last answer is used under its own date."""
    kept = json.loads(LIST.read_text(encoding="utf-8")) if LIST.exists() else {"asked": "", "parties": {}}
    try:
        answer = get_json("https://query.wikidata.org/sparql", form={"format": "json", "query": ASK % " ".join("wd:" + w for w in people)})["results"]["bindings"]
    except (OSError, ValueError):
        if kept["parties"]:
            return kept["parties"], kept["asked"]
        raise
    v, last = lambda b, k: b.get(k, {}).get("value"), lambda url: url.rsplit("/", 1)[1]
    found: dict[str, list[dict]] = {}
    for b in answer:
        m = {"party": last(v(b, "p")), "from": day(v(b, "s"), v(b, "sp")), "to": day(v(b, "e"), v(b, "ep")), "best": v(b, "r").endswith("PreferredRank")}
        if not re.fullmatch(r"Q\d+", m["party"]):
            continue  # "unknown party"
        if v(b, "e") and not m["to"]:
            continue  # it ended, but nobody knows when
        m["to"] = m["to"] or day(v(b, "g"), v(b, "gp"))  # a party that was dissolved has no members
        if m not in found.setdefault(last(v(b, "w")), []):
            found[last(v(b, "w"))].append(m)
    found = {w: sorted(found[w], key=lambda m: (m["from"], m["to"], m["party"])) for w in sorted(found)}
    if found == kept["parties"] and (date.fromisoformat(today) - date.fromisoformat(kept["asked"])).days < STILL_FRESH:
        return found, kept["asked"]
    LIST.write_text(json.dumps({"asked": today, "parties": found}, ensure_ascii=False, indent=0) + "\n", encoding="utf-8")
    return found, today


def party_name(b: dict) -> str | None:
    """Like a person's name, but a party may have a number in it, such as "Democrats 66"."""
    n = re.sub(r" \([^)]*\)$", "", b.get("title") or b.get("label") or "")
    return n if n and not n[0].islower() and len(n.split()) <= 9 and not ODD.search(re.sub(r"\b\d{1,4}\b", "", n)) else None


def meet(a: dict, b: dict) -> bool:
    return (not b["to"] or before(a["from"] or "0000", b["to"])) and (not a["to"] or before(b["from"] or "0000", a["to"]))


def during(terms: list[dict], member: list[dict]) -> tuple[list[dict], bool]:
    """The memberships that matter for these terms in office, and whether some were left out because two clash."""
    use, unclear = [], False
    for t in terms:
        now = [m for m in member if meet(m, t)]
        for choose in (lambda m: m["best"], lambda m: m["from"]):  # first what Wikidata prefers, then what has a date
            if any(a is not b and meet(a, b) and a["party"] != b["party"] for a in now for b in now) and any(map(choose, now)):
                now = [m for m in now if choose(m)]
        clear = [a for a in now if not any(a["party"] != b["party"] and meet(a, b) for b in now)]
        unclear |= len(clear) < len(now)
        use += [m for m in clear if m not in use]
    return use, unclear


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    known = json.loads(KNOWN.read_text(encoding="utf-8")) if KNOWN.exists() else {}
    who: dict[tuple[str, str], str] = {}  # (page, name on that page) -> Wikidata's number
    pages = [p for p in pages if p.kind == "country" and p.meta.get("wikidata")]
    for page in pages:
        called: dict[str, set] = {}
        for q, (title, label) in known.items():
            if n := name({"title": title, "label": label}, page.name):
                called.setdefault(n, set()).add(q)
        for r in (r for s in OFFICES for r in page.tables.get(s, []) if r["Name"] not in DELEGATES):
            if len(called.get(r["Name"], ())) == 1:  # two people with one name: better none than the wrong one
                who[page.slug, r["Name"]] = next(iter(called[r["Name"]]))
    if not who:
        return notes
    found, on = asked(sorted(set(who.values())), today)
    party = {q: "Independent" if q == NONE else party_name(b) for q, b in names({m["party"] for ms in found.values() for m in ms}).items()}
    for page in pages:
        rows, people = [], []
        for n in dict.fromkeys(r["Name"] for s in OFFICES for r in page.tables.get(s, [])):
            q = who.get((page.slug, n))
            if not q or q not in found:
                continue
            terms = [{"from": r["From"], "to": r["To"]} for s in OFFICES for r in page.tables.get(s, []) if r["Name"] == n]
            use, unclear = during(terms, found[q])
            if unclear and any(not t["to"] for t in terms) and not any(r["Name"] == n and not r["By"].startswith("feed:") for r in page.tables.get("Leaders' parties", [])):
                notes.append(f"{page.name}, Leaders' parties: Wikidata names two parties at once for {n}, so that was left out")
            # what an agent or a person wrote about someone's party counts, also when Wikidata has it under another name or day
            ours = [{"from": r["From"], "to": r["To"]} for r in page.tables.get("Leaders' parties", []) if r["Name"] == n and not r["By"].startswith("feed:")]
            use = [m for m in use if not any(meet(m, o) for o in ours)]
            new = {(party.get(m["party"]), m["from"]): m["to"] for m in use if party.get(m["party"])}
            rows += [{"Name": n, "Party": p, "From": a, "To": z, "Ref": "[^wikidata-parties]"} for (p, a), z in new.items()]
            people += [q] if new else []
        link = "https://query.wikidata.org/#" + urllib.parse.quote(
            "SELECT ?personLabel ?partyLabel ?from ?to WHERE { VALUES ?person { %s } ?person p:P102 ?m. ?m ps:P102 ?party. OPTIONAL { ?m pq:P580 ?from } OPTIONAL { ?m pq:P582 ?to } "
            'SERVICE wikibase:label { bd:serviceParam wikibase:language "en" } } ORDER BY ?personLabel ?from' % " ".join("wd:" + q for q in people), safe="")
        notes += merge(page, "Leaders' parties", "parties", rows, [Ref("wikidata-parties", f"Wikidata: party membership of leaders, {page.name}", link, "", on, "feed:parties")])
    return notes
