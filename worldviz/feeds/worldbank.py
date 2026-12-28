"""Economy, demographics and energy from the World Bank's World Development Indicators (CC BY 4.0)."""
from __future__ import annotations

from ..merge import merge
from ..model import Ref, write_series
from ..net import get_json

#        file          indicator             section        fact on the page                    unit
WANTED = [
    ("gdp", "NY.GDP.MKTP.CD", "Economy", "GDP", "US dollars"),
    ("gdp-per-person", "NY.GDP.PCAP.CD", "Economy", "GDP per person", "US dollars"),
    ("gdp-ppp", "NY.GDP.MKTP.PP.KD", "Economy", "GDP at purchasing power parity", "constant 2021 international dollars"),
    ("gdp-per-person-ppp", "NY.GDP.PCAP.PP.KD", "Economy", "GDP per person at purchasing power parity", "constant 2021 international dollars"),
    ("gdp-per-person-real", "NY.GDP.PCAP.KD", "Economy", "GDP per person at constant prices", "constant 2015 US dollars"),
    ("exports", "NE.EXP.GNFS.CD", "Economy", "Exports of goods and services", "US dollars"),
    ("imports", "NE.IMP.GNFS.CD", "Economy", "Imports of goods and services", "US dollars"),
    ("growth", "NY.GDP.MKTP.KD.ZG", "Economy", "GDP growth", "percent in a year"),
    ("inflation", "FP.CPI.TOTL.ZG", "Economy", "Inflation", "percent in a year"),
    ("unemployment", "SL.UEM.TOTL.ZS", "Economy", "Unemployment", "percent of the labour force"),
    ("resource-income", "NY.GDP.TOTL.RT.ZS", "Economy", "Income from natural resources", "percent of GDP"),
    ("gini", "SI.POV.GINI", "Economy", "Income or consumption inequality (Gini index)", "index from 0 to 100"),
    ("poverty", "SI.POV.DDAY", "Economy", "Living on less than 3 international dollars a day (2021 PPP)", "percent of population"),
    ("government-debt", "GC.DOD.TOTL.GD.ZS", "Economy", "Central government debt", "percent of GDP"),
    ("agriculture", "NV.AGR.TOTL.ZS", "Economy", "Value added by agriculture, forestry and fishing", "percent of GDP"),
    ("industry", "NV.IND.TOTL.ZS", "Economy", "Value added by industry including construction", "percent of GDP"),
    ("manufacturing", "NV.IND.MANF.ZS", "Economy", "Value added by manufacturing", "percent of GDP"),
    ("services", "NV.SRV.TOTL.ZS", "Economy", "Value added by services", "percent of GDP"),
    ("population", "SP.POP.TOTL", "Demographics", "Population", "people"),
    ("population-growth", "SP.POP.GROW", "Demographics", "Population growth", "percent in a year"),
    ("population-density", "EN.POP.DNST", "Demographics", "Population density", "people per square kilometre of land"),
    ("over-65", "SP.POP.65UP.TO.ZS", "Demographics", "Aged 65 and over", "percent"),
    ("under-15", "SP.POP.0014.TO.ZS", "Demographics", "Aged under 15", "percent"),
    ("fertility", "SP.DYN.TFRT.IN", "Demographics", "Births per woman", "children"),
    ("life-expectancy", "SP.DYN.LE00.IN", "Demographics", "Life expectancy at birth", "years"),
    ("infant-mortality", "SP.DYN.IMRT.IN", "Demographics", "Infant mortality", "deaths per 1000 live births"),
    ("literacy", "SE.ADT.LITR.ZS", "Demographics", "Adult literacy", "percent of people aged 15 and over"),
    ("internet-use", "IT.NET.USER.ZS", "Demographics", "Using the internet", "percent of population"),
    ("urban", "SP.URB.TOTL.IN.ZS", "Demographics", "Living in towns and cities", "percent"),
    ("migration", "SM.POP.NETM", "Demographics", "Net migration", "people in a year"),
    ("energy-electricity-access", "EG.ELC.ACCS.ZS", "Energy", "Access to electricity", "percent of population"),
    ("energy-use", "EG.USE.PCAP.KG.OE", "Energy", "Energy use per person", "kg of oil equivalent"),
    ("energy-fossil", "EG.USE.COMM.FO.ZS", "Energy", "Energy from fossil fuels", "percent of energy use"),
    ("energy-imported", "EG.IMP.CONS.ZS", "Energy", "Energy imported, net", "percent of energy use"),
    ("energy-co2", "EN.GHG.CO2.PC.CE.AR5", "Energy", "Carbon dioxide per person", "tonnes in a year"),
]

# Values outside these limits are mistakes at the source, such as Somalia's debt of 1220628% of GDP, and are left out.
LIMITS = {"government-debt": (0, 500)}


def number(v: float) -> str:
    return str(round(v)) if abs(v) >= 1000 else f"{v:.2f}".rstrip("0").rstrip(".")


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    pages = [p for p in pages if p.meta.get("iso3") and not p.meta.get("to")]
    if not pages:
        return notes
    by_iso = {p.meta["iso3"]: p for p in pages}
    by_slug = {p.slug: p for p in pages}
    found: dict[str, dict[str, list]] = {}
    for file, code, *_ in WANTED:  # everything is fetched before anything is written
        url = f"https://api.worldbank.org/v2/country/{';'.join(by_iso)}/indicator/{code}?format=json&per_page=20000"
        reply = get_json(url)
        if len(reply) < 2 or reply[0]["pages"] > 1:
            raise ValueError(f"unexpected reply for {code}: {str(reply)[:200]}")
        low, high = LIMITS.get(file, (float("-inf"), float("inf")))
        for r in reply[1] or []:
            if r["value"] is not None and low <= r["value"] <= high and int(r["date"]) >= int(by_iso[r["countryiso3code"]].meta["from"][:4]):
                found.setdefault(file, {}).setdefault(r["countryiso3code"], []).append((r["date"], r["value"]))
    facts: dict = {}
    for file, code, section, fact, unit in WANTED:
        link = lambda slug: f"https://data.worldbank.org/indicator/{code}?locations={by_slug[slug].meta.get('iso2', by_slug[slug].meta['iso3'])}"
        fresh = {by_iso[i].slug: {year: number(v) for year, v in values} for i, values in found.get(file, {}).items()}
        write_series(file, fresh, link, today)
        for slug, years in fresh.items():
            year = max(years)
            ref = Ref(f"worldbank-{file}", f"World Bank: {fact}, {by_slug[slug].name}", link(slug), "", today, "feed:worldbank")
            row = {"Fact": fact, "Value": years[year], "Unit": unit, "Year": year, "Ref": f"[^{ref.id}]"}
            facts.setdefault((slug, section), []).append((row, ref))
    for page in pages:
        for section in ("Economy", "Demographics", "Energy"):
            if got := facts.get((page.slug, section)):
                notes += merge(page, section, "worldbank", [r for r, _ in got], [r for _, r in got])
    return notes

