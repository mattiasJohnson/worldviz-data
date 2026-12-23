"""How much electricity countries make and use, and from what. Ember's data (CC BY 4.0), as tidied by Our World in Data.

Our World in Data fills years before 2000 from a source with stricter terms, so only 2000 onwards is read.
"""
from __future__ import annotations

import csv
import io

from ..merge import merge
from ..model import Ref, write_series
from ..net import get

RAW = "https://raw.githubusercontent.com/owid/energy-data/master/owid-energy-data.csv"
PAGE = "https://ourworldindata.org/electricity-mix"
FIRST = 2000
#        file                     columns added together                      fact on the page               unit         multiply by
WANTED = [
    ("electricity-made", ["electricity_generation"], "Electricity made", "kWh", 1e9),
    ("electricity-used", ["electricity_demand"], "Electricity used", "kWh", 1e9),
    ("electricity-nuclear", ["nuclear_share_elec"], "Electricity from nuclear", "percent", 1),
    ("electricity-hydro", ["hydro_share_elec"], "Electricity from hydropower", "percent", 1),
    ("electricity-wind", ["wind_share_elec"], "Electricity from wind", "percent", 1),
    ("electricity-solar", ["solar_share_elec"], "Electricity from solar", "percent", 1),
    ("electricity-bio", ["biofuel_share_elec", "other_renewables_share_elec_exc_biofuel"], "Electricity from bioenergy and other renewables", "percent", 1),
    ("electricity-gas", ["gas_share_elec"], "Electricity from gas", "percent", 1),
    ("electricity-coal", ["coal_share_elec"], "Electricity from coal", "percent", 1),
    ("electricity-oil", ["oil_share_elec"], "Electricity from oil and other fossil fuels", "percent", 1),
]


def number(v: float) -> str:
    return str(round(v)) if abs(v) >= 1000 else f"{v:.1f}".removesuffix(".0")


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    by_iso = {p.meta["iso3"]: p for p in pages if p.meta.get("iso3") and not p.meta.get("to")}
    if not by_iso:
        return notes
    table = [r for r in csv.DictReader(io.StringIO(get(RAW).decode("utf-8"))) if r["iso_code"] in by_iso and int(r["year"]) >= FIRST]
    ref = Ref("ember-electricity", "Ember, yearly electricity data, via Our World in Data", PAGE, "", today, "feed:electricity")
    facts: dict = {}
    for file, columns, fact, unit, scale in WANTED:
        fresh: dict[str, dict[str, str]] = {}
        for r in table:
            if all(r[c] for c in columns):  # a gap in any part would make the sum too low
                fresh.setdefault(by_iso[r["iso_code"]].slug, {})[r["year"]] = number(sum(float(r[c]) for c in columns) * scale)
        write_series(file, fresh, lambda slug: PAGE, today)
        for slug, years in fresh.items():
            year = max(years)
            facts.setdefault(slug, []).append({"Fact": fact, "Value": years[year], "Unit": unit, "Year": year, "Ref": f"[^{ref.id}]"})
    for page in by_iso.values():
        if rows := facts.get(page.slug):
            notes += merge(page, "Energy", "electricity", rows, [ref])
    return notes
