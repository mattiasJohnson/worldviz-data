"""How a feed's rows enter a page.

A feed owns the rows marked 'feed:<name>' and may add, change or remove those.
It never touches a row by an agent or a person. Where the two disagree, the
existing row stays and the disagreement is reported.
"""
from __future__ import annotations

from datetime import date

from .check import before
from .model import KEYS, LEADER, TABLES, Page, Ref


STILL_FRESH = 30  # days before an unchanged source gets a new date


def recent(ref: Ref, was: Ref | None) -> Ref:
    """The source as it was, when only its date would change and that date is recent. So a night without news changes no page."""
    if was and was.checked and (was.title, was.url, was.quote, was.by) == (ref.title, ref.url, ref.quote, ref.by):
        try:
            if 0 <= (date.fromisoformat(ref.checked) - date.fromisoformat(was.checked)).days < STILL_FRESH:
                return was
        except ValueError:
            pass
    return ref


def same(a: dict, b: dict) -> bool:
    return all(a[k] == b[k] for k in a if k not in ("Ref", "By", "Office"))


def clash(section: str, a: dict, b: dict) -> bool:
    """True when the rows claim the same slot: same key, or for offices, overlapping terms."""
    if all(a[k] == b[k] for k in KEYS[section]):
        return True
    if TABLES[section] is LEADER or section == "Parliament":   # who sits in parliament is written down as a whole, never half by a feed
        return before(a["From"], b["To"] or "9999") and before(b["From"], a["To"] or "9999")
    return False


def merge(page: Page, section: str, feed: str, rows: list[dict], refs: list[Ref]) -> list[str]:
    owner = f"feed:{feed}"
    old = page.tables.get(section, [])
    kept = [r for r in old if r["By"] != owner]
    conflicts, new = [], []
    for row in rows:
        row = {**row, "By": owner}
        hits = [k for k in kept if clash(section, k, row)]
        if not hits:
            new.append(row)
        elif not any(same(h, row) for h in hits):
            h = hits[0]
            show = lambda r: ", ".join(v for k, v in r.items() if v and k not in ("Ref", "By"))
            conflicts.append(f"{page.name}, {section}: kept [{show(h)}] by {h['By']}; {feed} says [{show(row)}]")
    if rows:
        # The feed's rows go back to where they were, so that a run without news changes nothing.
        first = next((n for n, r in enumerate(old) if r["By"] == owner), len(old))
        above = sum(r["By"] != owner for r in old[:first])
        merged = kept[:above] + new + kept[above:]
        if "From" in TABLES[section]:
            merged.sort(key=lambda r: (r["From"], r.get("Chamber", ""), -int(r["Seats"]) if r.get("Seats", "").isdigit() else 0))
        if section == "Presidential elections":
            merged.sort(key=lambda r: r["Date"])
        page.tables[section] = merged
        for ref in refs:
            uses = lambda table: [r for r in table if f"[^{ref.id}]" in r["Ref"]]
            page.refs[ref.id] = recent(ref, page.refs.get(ref.id)) if uses(old) == uses(merged) else ref
    return conflicts
