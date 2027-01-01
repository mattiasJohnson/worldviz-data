"""Who each country trades with and in what, from CEPII's BACI (Etalab 2.0: free to reuse with credit).

BACI is about 300 MB and comes out once a year, in January. A run that finds no newer version downloads nothing.
"""
from __future__ import annotations

import csv
import io
import re
import tempfile
import zipfile
from collections import defaultdict
from pathlib import Path

from ..merge import merge
from ..model import Ref, load_all
from ..net import get, save_to

PAGE = "https://www.cepii.fr/CEPII/en/bdd_modele/bdd_modele_item.asp?id=37"
FILE = re.compile(r"https://www\.cepii\.fr/DATA_DOWNLOAD/baci/data/BACI_HS22_V(\d{6})\.zip")
TOP = 10
OTHER_CODES = {"TWN": "490"}  # BACI lists Taiwan as "Other Asia, not elsewhere specified"
# The two-digit chapters of the Harmonized System, in short words.
CHAPTERS = dict(line.split(" ", 1) for line in """01 Live animals
02 Meat
03 Fish and seafood
04 Dairy, eggs and honey
05 Other animal products
06 Plants and flowers
07 Vegetables
08 Fruit and nuts
09 Coffee, tea and spices
10 Cereals
11 Flour, malt and starch
12 Oil seeds and grains
13 Gums and resins
14 Other vegetable products
15 Fats and oils
16 Prepared meat and fish
17 Sugar
18 Cocoa
19 Baked goods and cereal foods
20 Prepared vegetables and fruit
21 Other prepared food
22 Drinks
23 Animal feed
24 Tobacco
25 Salt, stone and cement
26 Ores
27 Oil, gas, coal and electricity
28 Inorganic chemicals
29 Organic chemicals
30 Medicines
31 Fertilisers
32 Paints and dyes
33 Perfume and cosmetics
34 Soap and wax
35 Glues and enzymes
36 Explosives
37 Photographic goods
38 Other chemicals
39 Plastics
40 Rubber
41 Hides and leather
42 Leather goods
43 Furs
44 Wood
45 Cork
46 Basketware
47 Wood pulp
48 Paper
49 Books and print
50 Silk
51 Wool
52 Cotton
53 Other plant fibres
54 Synthetic filaments
55 Synthetic staple fibres
56 Felt, rope and twine
57 Carpets
58 Special fabrics
59 Coated fabrics
60 Knitted fabrics
61 Knitted clothes
62 Woven clothes
63 Other textiles
64 Shoes
65 Hats
66 Umbrellas
67 Feathers and artificial flowers
68 Stone and cement articles
69 Ceramics
70 Glass
71 Gold, gems and jewellery
72 Iron and steel
73 Iron and steel articles
74 Copper
75 Nickel
76 Aluminium
78 Lead
79 Zinc
80 Tin
81 Other base metals
82 Tools and cutlery
83 Other metal articles
84 Machinery and computers
85 Electronics and electrical equipment
86 Trains
87 Cars and other vehicles
88 Aircraft and spacecraft
89 Ships
90 Optical and medical instruments
91 Clocks and watches
92 Musical instruments
93 Weapons
94 Furniture and lamps
95 Toys and sports goods
96 Other manufactured goods
97 Art and antiques
99 Goods not classified elsewhere""".split("\n"))


def add_up(rows, wanted: set[str]) -> dict:
    """{(country, flow, kind): {partner or chapter: thousand dollars}} from lines of year,exporter,importer,product,value,quantity."""
    pairs: dict = defaultdict(float)
    for line in rows:  # tens of millions of lines, so this loop stays bare
        _, i, j, k, v, _ = line.split(",")
        if i in wanted or j in wanted:
            pairs[i, j, k.strip().zfill(6)[:2]] += float(v)
    out: dict = defaultdict(lambda: defaultdict(float))
    for (i, j, k), v in pairs.items():
        for me, other, flow in ((i, j, "Exports"), (j, i, "Imports")):
            if me in wanted:
                out[me, flow, "partner"][other] += v
                out[me, flow, "product"][k] += v
    return out


def legible(name: str) -> str:
    """BACI's list of countries has letters that were encoded twice, such as "CÃ´te d'Ivoire"."""
    try:
        return name.encode("cp1252").decode("utf-8")
    except UnicodeError:
        return name


def partner_names(codes: list[dict], everywhere) -> dict[str, str]:
    """{BACI's code: what to call the place}: the name of its page if it has one, whether or not that page is being updated."""
    out = {c["country_code"]: legible(c["country_name"]) for c in codes}
    by_iso = iso_codes(codes)
    for p in everywhere:
        if p.meta.get("iso3") and not p.meta.get("to") and (code := OTHER_CODES.get(p.meta["iso3"]) or by_iso.get(p.meta["iso3"])):
            out[code] = p.name
    return out


def iso_codes(codes: list[dict]) -> dict[str, str]:
    return {c["country_iso3"]: c["country_code"] for c in reversed(codes) if "..." not in c["country_name"]}  # "(...1990)" marks a former state


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    pages = [p for p in pages if p.kind == "country" and p.meta.get("iso3") and not p.meta.get("to")]
    if not pages:
        return notes
    address = max(FILE.finditer(get(PAGE).decode("latin-1")), key=lambda m: m[1])
    version = f"baci-{address[1]}"
    pages = [p for p in pages if version not in p.refs]
    if not pages:
        return notes
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "baci.zip"
        save_to(address[0], path)
        with zipfile.ZipFile(path) as z:
            names = {n.split("_")[0] if n.startswith("country") else n: n for n in z.namelist()}
            with z.open(names["country"]) as f:
                codes = list(csv.DictReader(io.TextIOWrapper(f, "utf-8")))
            called, by_iso = partner_names(codes, load_all()), iso_codes(codes)
            code = {p.slug: OTHER_CODES.get(p.meta["iso3"]) or by_iso.get(p.meta["iso3"]) for p in pages}
            newest = max(n for n in names if "_Y" in n)
            year = re.search(r"_Y(\d{4})_", newest)[1]
            with z.open(newest) as f:
                rows = io.TextIOWrapper(f, "utf-8")
                next(rows)
                totals = add_up(rows, {c for c in code.values() if c})
    ref = Ref(version, f"CEPII, BACI trade data, version {address[1]}", PAGE, "", today, "feed:trade")
    for page in pages:
        table = []
        for flow in ("Exports", "Imports"):
            for kind in ("partner", "product"):
                found = totals.get((code[page.slug], flow, kind), {})
                total = sum(found.values())
                for key, v in sorted(found.items(), key=lambda x: -x[1])[:TOP]:
                    who = called.get(key, key) if kind == "partner" else CHAPTERS.get(key, f"Chapter {key}")
                    table.append({"Flow": flow, "Kind": kind, "Name": who, "Value": f"{v * 1000:.0f}", "Unit": "US dollars", "Share": f"{v / total * 100:.1f}", "Year": year, "Ref": f"[^{version}]"})
        if table:
            notes += merge(page, "Trade", "trade", table, [ref])
        else:
            notes.append(f"{page.name}, Trade: BACI has no figures under its code")
    return notes
