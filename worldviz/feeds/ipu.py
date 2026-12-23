"""Seats per party and the next expected election, from the Inter-Parliamentary Union's Parline (CC BY-NC-SA 4.0)."""
from __future__ import annotations

import calendar
import re

from ..merge import merge
from ..model import Ref
from ..net import get_json

API = "https://api.data.ipu.org/v1"
CHAMBER = {"SE-LC01": "Riksdag", "DE-LC01": "Bundestag", "US-LC01": "House of Representatives", "CN-LC01": "National People's Congress", "IR-LC01": "Majles"}


def val(attributes: dict, key: str):
    x = attributes.get(key)
    if isinstance(x, dict) and "value" in x:
        x = x["value"]
    return x


def pages_of(path: str) -> list[dict]:
    out, n = [], 1
    while True:
        d = get_json(f"{API}/{path}&page[size]=100&page[number]={n}")
        out += d["data"]
        if n * 100 >= d["meta"]["total"]:
            return out
        n += 1


def expected(date: str) -> str:
    """Parline writes 'some time that month' as the last day of the month."""
    y, m, d = map(int, date[:10].split("-"))
    return date[:7] if d == calendar.monthrange(y, m)[1] else date[:10]


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    for page in pages:
        iso = page.meta.get("iso2")
        if not iso or page.kind != "country" or page.meta.get("to"):
            continue
        names = {p["political_party_code"]: p["party_name"]["en"] for p in pages_of(f"political_parties?filters[]=political_party_country:eq:{iso}")}
        found = []
        for e in pages_of(f"elections?filters[]=country_code:eq:{iso}"):
            a = e["attributes"]
            when = (val(a, "election_date") or {}).get("from")
            if when and "-LC" in e["id"]:  # the lower or only chamber
                found.append((when[:10], e["id"], a))
        found.sort(key=lambda x: x[0])
        found = [f for f in found if (val(f[2], "scope_of_elections") or {}).get("term") != "partial_renewal"]
        rows, refs = [], []
        for n, (when, code, a) in enumerate(found):
            chamber = code.rsplit("-E", 1)[0]
            # Parline sends some numbers as text
            seats = [{"party": s["party"], "n": int(s["total_number_of_seats"])} for s in val(a, "seats_per_parties") or [] if int(s["total_number_of_seats"] or 0)]
            total, at_stake = sum(s["n"] for s in seats), int(val(a, "number_of_seats_at_stake") or 0)
            if not seats:
                continue
            if at_stake and total > at_stake:
                notes.append(f"{page.name}, Parliament: Parline lists {total} seats for {when} but only {at_stake} were elected, so that election was left out")
                continue
            ref = Ref(f"ipu-{when}", f"IPU Parline: {page.name}, election of {when}", f"https://data.ipu.org/parliament/{iso}/{chamber}/election/{code}", "", today, "feed:ipu")
            refs.append(ref)
            by_party: dict[str, int] = {}
            for s in seats:
                label = names.get(s["party"]) or re.sub(r"^[a-z]{2}-|_\d+$", "", s["party"] or "not named").replace("_", " ").capitalize()
                by_party[label] = by_party.get(label, 0) + s["n"]
            if at_stake and total < at_stake:
                by_party["Not listed by the source"] = at_stake - total
            end = found[n + 1][0] if n + 1 < len(found) else ""
            for label, count in by_party.items():
                rows.append({"Chamber": CHAMBER.get(chamber, "Parliament"), "Party": label, "Seats": str(count), "From": when, "To": end, "Ref": f"[^{ref.id}]"})
        notes += merge(page, "Parliament", "ipu", rows, refs)
        rows, refs = [], []
        if found and not page.meta.get("appointed") and not page.meta.get("no_elections") and (nxt := val(found[-1][2], "expect_date_next_election")) and nxt[:10] >= today:
            when, code, _ = found[-1]
            refs = [Ref("ipu-next", f"IPU Parline: {page.name}, next expected election", f"https://data.ipu.org/parliament/{iso}/{code.rsplit('-E', 1)[0]}/election/{code}", "", today, "feed:ipu")]
            rows = [{"Election": "Parliament", "Level": "national", "Date": expected(nxt), "Certainty": "expected", "Ref": "[^ipu-next]"}]
        notes += merge(page, "Upcoming elections", "ipu", rows, refs)
    return notes
