"""Population and GDP of regions inside EU countries, and of overseas parts of France,, from Eurostat (free to reuse with credit)."""
from __future__ import annotations

from ..merge import merge
from ..model import Ref, write_series
from ..net import get_json

API = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/"
#        file           dataset           fixed choices                 section         fact          unit     multiply by
WANTED = [
    ("gdp-euro", "nama_10r_2gdp", "unit=MIO_EUR", "Economy", "GDP", "euro", 1e6),
    ("gdp-per-person-euro", "nama_10r_2gdp", "unit=EUR_HAB", "Economy", "GDP per person", "euro", 1),
    ("population", "demo_r_d2jan", "sex=T&age=TOTAL", "Demographics", "Population", "people", 1),
]


def values(reply: dict) -> dict[str, dict[str, float]]:
    """{region code: {year: value}} from Eurostat's flat list, where only region and year vary."""
    if reply["id"][-2:] != ["geo", "time"] or any(n != 1 for n in reply["size"][:-2]):
        raise ValueError(f"unexpected layout: {reply['id']} {reply['size']}")
    geo, time = (reply["dimension"][d]["category"]["index"] for d in ("geo", "time"))
    out: dict = {}
    for g, i in geo.items():
        for t, j in time.items():
            v = reply["value"].get(str(i * len(time) + j))
            if v is not None:
                out.setdefault(g, {})[t] = v
    return out


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    pages = [p for p in pages if p.meta.get("nuts")]
    if not pages:
        return notes
    geo = "&".join(f"geo={p.meta['nuts']}" for p in pages)
    replies = [(w, values(get_json(f"{API}{w[1]}?format=JSON&{w[2]}&{geo}"))) for w in WANTED]
    facts: dict = {}
    for (file, dataset, _, section, fact, unit, scale), found in replies:
        link = f"https://ec.europa.eu/eurostat/databrowser/view/{dataset}/default/table"
        fresh = {p.slug: {y: str(round(v * scale)) for y, v in found.get(p.meta["nuts"], {}).items()} for p in pages}
        write_series(file, fresh, lambda slug: link, today)
        for p in pages:
            if fresh[p.slug]:
                year = max(fresh[p.slug])
                ref = Ref(f"eurostat-{file}", f"Eurostat, {dataset}: {p.name} ({p.meta['nuts']})", link, "", today, "feed:eurostat")
                row = {"Fact": fact, "Value": fresh[p.slug][year], "Unit": unit, "Year": year, "Ref": f"[^{ref.id}]"}
                facts.setdefault((p.slug, section), []).append((row, ref))
    for p in pages:
        for section in ("Economy", "Demographics"):
            if got := facts.get((p.slug, section)):
                notes += merge(p, section, "eurostat", [r for r, _ in got], [r for _, r in got])
    return notes
