"""What the weekly check should look at, so that each run is small and every page gets its turn. See WEEKLY.md."""
from __future__ import annotations

from datetime import date

from .model import Page, Ref, holder

OFFICES = ("Real power", "Head of state", "Head of government")


def offices(pages: list[Page], numbers: list[str], today: str) -> list[tuple[str, str, str, str]]:
    """(country, table, name, since) for whoever leads the key countries now. A dash means the wiki names nobody."""
    out = []
    for p in pages:
        if p.kind == "country" and p.meta.get("map") in numbers and not p.meta.get("to"):
            for section in OFFICES:
                if section in p.tables:
                    row = holder(p, section, today)
                    out.append((p.name, section, row["Name"] if row else "-", row["From"] if row else "-"))
    return out


def sources(pages: list[Page]) -> list[tuple[str, Ref]]:
    """Every quoted source that no feed looks after, those without a second check first and then the ones checked longest ago."""
    return sorted(((p.slug, r) for p in pages for r in p.refs.values() if r.quote and not r.by.startswith("feed:")), key=lambda x: (x[1].checked, x[0], x[1].id))


def turn(pages: list[Page], today: str, n: int) -> list[Page]:
    """The pages to read through this week: the next n countries, starting over after the last."""
    countries = [p for p in pages if p.kind == "country"]
    week = date.fromisoformat(today).toordinal() // 7
    return [countries[(week * n + i) % len(countries)] for i in range(min(n, len(countries)))]
