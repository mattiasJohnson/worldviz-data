"""Mine and refinery output from the USGS Mineral Commodity Summaries (US public domain).

The USGS publishes these once a year. This reads the copy that Datopian keeps as one tidy file,
and links to it because it names the USGS table behind each figure.
"""
from __future__ import annotations

import csv
import io

from ..merge import merge
from ..model import Ref
from ..net import get

RAW = "https://raw.githubusercontent.com/datasets/world-mineral-production/main/data/mineral-statistics.csv"
PAGE = "https://github.com/datasets/world-mineral-production/blob/main/data/mineral-statistics.csv"
TITLE = "USGS Mineral Commodity Summaries 2026, as one table"
UNITS = {"thousand metric tons": ("tonnes", 1e3), "metric tons": ("tonnes", 1), "tons": ("tonnes", 1), "kilograms": ("kilograms", 1),
         "thousand metric dry tons": ("tonnes, dry", 1e3), "million metric tons": ("tonnes", 1e6), "thousands of carats": ("carats", 1e3),
         "million carats": ("carats", 1e6), "million cubic meters": ("cubic metres", 1e6), "million liters": ("litres", 1e6)}
LEAST = 0.5  # percent of world output below which a country's figure is left out, to keep the pages readable


def resource(r: dict) -> str:
    """'Copper, refinery production': the detail matters, because mining and refining are different things."""
    what = r["detail"].split(": rounded")[0].replace(": ", ", ").strip()
    what = what[:1].lower() + what[1:]
    what = what.removeprefix(r["commodity"].lower() + " ")
    return f"{r['commodity']}, {what}" if "roduction" in what else f"{r['commodity']}, {what}, production"


def pick(table: list[dict]) -> dict[str, list[dict]]:
    """{country: rows} for the latest year that has both the country and the world total."""
    made = [r for r in table if r["measure"] == "Production" and r["value"] and r["unit"] in UNITS]
    key = lambda r: (r["table"], resource(r), r["unit"], r["year"])
    world = {key(r): float(r["value"]) for r in made if r["country"] == "World total"}
    best: dict = {}
    for r in made:
        total, v = world.get(key(r)), float(r["value"])
        if r["country"] == "World total" or not total or not v:
            continue
        slot = (r["country"], resource(r))
        if slot not in best or r["year"] > best[slot]["Year"]:
            unit, scale = UNITS[r["unit"]]
            best[slot] = {"Resource": slot[1], "Value": f"{v * scale:.0f}", "Unit": unit, "World share": f"{v / total * 100:.1f}", "Year": r["year"], "Ref": "[^usgs-minerals]"}
    out: dict[str, list[dict]] = {}
    for (country, _), row in best.items():
        if float(row["World share"]) >= LEAST:
            out.setdefault(country, []).append(row)
    for rows in out.values():
        rows.sort(key=lambda r: (-float(r["World share"]), r["Resource"]))
    return out


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    found = pick(list(csv.DictReader(io.StringIO(get(RAW).decode("utf-8-sig")))))
    for page in pages:
        rows = found.get(page.meta.get("usgs", page.name)) if page.kind == "country" and not page.meta.get("to") else None
        if rows:
            old = page.refs.get("usgs-minerals")
            same = old and [{k: v for k, v in r.items() if k != "By"} for r in page.tables.get("Resources", []) if r["By"] == "feed:minerals"] == rows
            notes += merge(page, "Resources", "minerals", rows, [Ref("usgs-minerals", TITLE, PAGE, "", old.checked if same else today, "feed:minerals")])
    return notes
