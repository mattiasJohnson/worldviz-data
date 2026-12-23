"""Leaders, seats and next elections of the 16 German states, from tables on English Wikipedia.

Only facts are taken, never wording. Each fact keeps the table row it came from as its quote, and a row
whose seats do not add up to the parliament's stated size is refused. Leader changes wait for a person.
"""
from __future__ import annotations

import re
import urllib.error
from datetime import datetime

from ..htmltext import table_with, text
from ..merge import merge
from ..model import Ref
from ..net import get

WIKI = "https://en.wikipedia.org/wiki/"
LEADERS = WIKI + "Minister-president_%28Germany%29"
SEATS = WIKI + "Composition_of_the_German_state_parliaments"
FULL = {"CDU/CSU": "Christian Democratic Union (CDU)", "SPD": "Social Democratic Party (SPD)", "AfD": "Alternative for Germany (AfD)",
        "Greens": "Alliance 90/The Greens", "The Left": "The Left", "FW": "Free Voters", "FDP": "Free Democratic Party (FDP)", "BSW": "Sahra Wagenknecht Alliance (BSW)"}
OTHERS = {"Ind.": "Independents", "BD": "Alliance Germany (BD)", "SSW": "South Schleswig Voters' Association (SSW)"}
MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December"


def iso(s: str) -> str:
    return datetime.strptime(s, "%d %B %Y").date().isoformat()


def leader(row: dict, title: str) -> tuple[str, str, str]:
    """(name, party, day they took office)"""
    cell = row["Head of government Date of birth"].split(" (")[0].strip()
    return cell.removeprefix(title).strip(), row["Party"], iso(row["Took office"])


def seats(row: dict, state: str) -> list[tuple[str, int]]:
    total = int(row["Seats (Majority)"].split()[0])
    out = [(FULL[k], int(row[k])) for k in FULL if row[k].isdigit()]
    if state == "Bavaria":
        out = [("Christian Social Union (CSU)" if n.startswith("Christian") else n, v) for n, v in out]
    out += [(OTHERS.get(n, n), int(v)) for v, n in re.findall(r"(\d+) \(([^)]+)\)", row["Others"])]
    if sum(v for _, v in out) != total:
        raise ValueError(f"{state}: the parties add up to {sum(v for _, v in out)} seats, not {total}")
    return sorted(out, key=lambda x: -x[1])


def polling_day(state: str, year: str) -> tuple[str, str, str] | None:
    """(day, sentence, address) if the election's own article gives a day."""
    url = f"{WIKI}{year}_{state.replace(' ', '_')}_state_election"
    try:
        words = text(get(url).decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    m = re.search(rf"(?:will be|scheduled to be|scheduled) (?:held )?(?:on|for) (\d{{1,2}} (?:{MONTHS}) {year})", words)
    return (iso(m[1]), m[0], url) if m else None


def closed(page, section: str, new: dict) -> list[dict]:
    """This feed's earlier rows, with the last ones ended where the new ones begin. History is kept."""
    out = []
    for r in page.tables.get(section, []):
        if r["By"] == "feed:german-states" and r["From"] != new["From"]:
            out.append({**{k: v for k, v in r.items() if k != "By"}, "To": r["To"] or new["From"]})
    return out


def quote(row: dict) -> str:
    """The whole table row, as its cells read from left to right."""
    return " ".join(v for v in row.values() if v).replace('"', "'")


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    pages = [p for p in pages if p.kind == "region" and p.meta["country"] == "germany"]
    if not pages:
        return notes
    leaders = {r["State"]: r for r in table_with(get(LEADERS).decode("utf-8", "replace"), "State", "Took office", "Next election")}
    parties = {r["State"]: r for r in table_with(get(SEATS).decode("utf-8", "replace"), "State", "SPD", "Next election")}
    for page in pages:
        state, title = page.name, page.meta["government_title"]
        row = leaders[state]
        who, party, since = leader(row, title)
        ref = Ref(f"head-{since}", "Wikipedia: Minister-president (Germany)", LEADERS, " ... ".join((state, who, party, row["Took office"])), today, "feed:german-states")
        new = {"Name": who, "Office": f"{title} ({party})", "From": since, "To": "", "Ref": f"[^{ref.id}]"}
        old = closed(page, "Head of government", new)
        notes += merge(page, "Head of government", "german-states", [*old, new], [ref])

        row = parties[state]
        start = row["Last election"][:4]
        ref = Ref(f"seats-{start}", "Wikipedia: Composition of the German state parliaments", SEATS, quote(row), today, "feed:german-states")
        try:
            found = seats(row, state)
        except ValueError as e:  # one wrong row on Wikipedia must not hold up the other states
            notes.append(f"{page.name}, Parliament: left as it was, because Wikipedia's row does not add up. {e}")
        else:
            new_rows = [{"Chamber": page.meta["parliament"], "Party": n, "Seats": str(v), "From": start, "To": "", "Ref": f"[^{ref.id}]"} for n, v in found]
            old = closed(page, "Parliament", new_rows[0])
            notes += merge(page, "Parliament", "german-states", [*old, *new_rows], [ref])

        year = row["Next election"][:4]
        day = polling_day(state, year) if int(year) <= int(today[:4]) + 1 else None
        when, words, url = day or (year, quote(row), SEATS)
        ref = Ref("next-election", f"Wikipedia: {year} {state} state election" if day else "Wikipedia: Composition of the German state parliaments", url, words, today, "feed:german-states")
        notes += merge(page, "Upcoming elections", "german-states", [{"Election": f"{page.meta['parliament']} election", "Level": "regional", "Date": when, "Certainty": "confirmed" if day else "expected", "Ref": f"[^{ref.id}]"}], [ref])
    return notes
