"""Import the pinned historical statistical releases; no dependencies beyond Python.

This is a deliberately manual import, not a nightly feed: a new release needs a
new review of geography, units and licensing. See DATA-GAPS.md for the sources.
"""
from __future__ import annotations

import argparse
import csv
import gzip
import posixpath
import re
import zipfile
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from xml.etree import ElementTree as ET

from . import model
from .model import Page, Ref, SERIES

MPD = 'https://doi.org/10.34894/INZBF2'
WPP = 'https://population.un.org/wpp/'
UN = 'https://data.un.org/Data.aspx?d=SNAAMA&f=grID%3A101%3BcurrID%3AUSD%3BpcFlag%3A{pc}%3BitID%3A9%3BcrID%3A{code}'
TAIWAN = 'https://eng.stat.gov.tw/News_Content.aspx?n=4302&s=232171'

# Historical aggregate codes are explicitly mapped, never inferred from a modern ISO code.
# Full years only; exclude occupation, partition, and successor-state aggregates.
FORMER = {
    'CSK': ('czechoslovakia', ((1920, 1937), (1946, 1992)), 200),
    'SUN': ('soviet-union', ((1946, 1990),), 810),
    'YUG': ('yugoslavia', ((1920, 1940), (1946, 1990)), 890),
}
# Geographic breaks not expressed by the page's beginning date. The German
# series describe the territory of reunited Germany, not the pre-1990 FRG.
FIRST = {'DEU': 1991, 'ETH': 1994, 'PAK': 1972, 'BES': 2011, 'SDN': 2012}
# MPD includes former Sudan and mainland Tanzania, neither matches the page.
MPD_SKIP = {'SDN', 'TZA'}


def years(page: Page, year: int, code: str) -> bool:
    if code in FORMER:
        return any(a <= year <= b for a, b in FORMER[code][1])
    first = page.meta['from']
    start = int(first[:4]) + (len(first) > 4 and first not in (first[:4] + '-01', first[:4] + '-01-01'))
    return year >= max(1886, start, FIRST.get(code, 0)) and not page.meta.get('to')


def positive(value: str | None) -> Decimal | None:
    try:
        n = Decimal(value or '')
        return n if n.is_finite() and n > 0 else None
    except InvalidOperation:
        return None


def xlsx_rows(path: Path, sheet: str | None = None):
    """Read values (including cached formula values) in the source workbook."""
    ns = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    rel = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
    with zipfile.ZipFile(path) as z:
        w = ET.fromstring(z.read('xl/workbook.xml'))
        sheets = w.find(ns + 'sheets')
        s = next(x for x in sheets if sheet is None or x.attrib['name'] == sheet)
        rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        target = next(x.attrib['Target'] for x in rels if x.attrib['Id'] == s.attrib[rel + 'id'])
        file = target.lstrip('/') if target.startswith('/') else posixpath.join('xl', target)
        strings = []
        if 'xl/sharedStrings.xml' in z.namelist():
            strings = [''.join(t.text or '' for t in x.iter(ns + 't'))
                       for x in ET.fromstring(z.read('xl/sharedStrings.xml'))]
        with z.open(file) as data:
            for _, row in ET.iterparse(data, events=('end',)):
                if row.tag != ns + 'row':
                    continue
                cells = []
                for c in row.findall(ns + 'c'):
                    col = 0
                    for ch in re.match(r'[A-Z]+', c.attrib['r'])[0]:
                        col = col * 26 + ord(ch) - 64
                    cells.extend([None] * (col - len(cells)))
                    v = c.findtext(ns + 'v')
                    if c.get('t') == 's' and v is not None:
                        v = strings[int(v)]
                    elif c.get('t') == 'inlineStr':
                        v = ''.join(t.text or '' for t in c.iter(ns + 't'))
                    cells[col - 1] = v
                yield cells
                row.clear()


def wide_mpd(path: Path, sheet: str) -> dict[tuple[str, int], Decimal]:
    rows = iter(xlsx_rows(path, sheet))
    next(rows); next(rows)
    codes = next(rows)
    if codes[0] != 'year' or 'CSK' not in codes or 'SUN' not in codes or 'YUG' not in codes:
        raise ValueError(f'Unexpected MPD layout in {sheet}')
    found = {}
    for r in rows:
        if r and r[0] and r[0].isdigit():
            for code, v in zip(codes[1:], r[1:]):
                if n := positive(v):
                    found[code, int(r[0])] = n
    return found


def un_ama(path: Path, per_person: bool) -> dict[tuple[int, int], Decimal]:
    rows = iter(xlsx_rows(path))
    head = next(r for r in rows if r and r[0] == 'CountryID')
    offset = 2 if per_person else 3
    if head[:2] != ['CountryID', 'Country'] or head[offset] != '1970':
        raise ValueError('Unexpected UN national accounts workbook layout')
    found = {}
    for r in rows:
        if not r or not r[0] or not r[0].isdigit() or (not per_person and r[2] != 'Gross Domestic Product (GDP)'):
            continue
        for y, v in zip(head[offset:], r[offset:]):
            if y and y.isdigit() and (n := positive(v)):
                found[int(r[0]), int(y)] = n
    if not found:
        raise ValueError('Empty UN national accounts data')
    return found


def import_data(mpd: Path, wpp: Path, gdp: Path, per_person: Path, today: str) -> dict[str, list[dict]]:
    pages = [p for p in model.load_all() if p.kind in ('country', 'territory')]
    by_slug = {p.slug: p for p in pages}
    by_iso = {p.meta['iso3']: p for p in pages if p.meta.get('iso3') and not p.meta.get('to')}
    by_iso.update({c: by_slug[spec[0]] for c, spec in FORMER.items()})
    # WPP's LocID is UN M49 for countries/areas. Never map aggregates or missing ISO codes.
    m49 = {spec[2]: c for c, spec in FORMER.items()}
    out: dict[str, list[dict]] = defaultdict(list)

    def add(file, page, y, value, source):
        out[file].append(dict(zip(SERIES, (page.slug, str(y), str(round(value)), source, today))))

    with gzip.open(wpp, 'rt', encoding='utf-8-sig', newline='') as f:
        for r in csv.DictReader(f):
            c = r['ISO3_code']
            if r['LocTypeName'] != 'Country/Area' or c not in by_iso or c in FORMER:
                continue
            m49[int(r['LocID'])] = c
            y = int(r['Time'])
            # In WPP 2024, 1950–2023 are estimates; 2024 onwards are projections.
            if 1950 <= y <= 2023 and years(by_iso[c], y, c) and (v := positive(r['TPopulation1July'])):
                add('population', by_iso[c], y, v * 1000, WPP)

    # UN national accounts are nominal US dollars; 2024 is the last year in this release.
    for file, path, pc in [('gdp', gdp, False), ('gdp-per-person', per_person, True)]:
        for (number, y), v in un_ama(path, pc).items():
            if (c := m49.get(number)) and years(by_iso[c], y, c) and 1970 <= y <= 2024:
                add(file, by_iso[c], y, v, UN.format(pc=int(pc), code=number))

    # Do not combine 2011 international dollars with nominal or constant 2021 dollars.
    pops = wide_mpd(mpd, 'Population')
    incomes = wide_mpd(mpd, 'GDPpc')
    for (c, y), v in pops.items():
        if c in by_iso and c not in MPD_SKIP and years(by_iso[c], y, c) and y <= 2022:
            add('population', by_iso[c], y, v * 1000, MPD)
    for (c, y), v in incomes.items():
        if c in by_iso and c not in MPD_SKIP and years(by_iso[c], y, c) and y <= 2022:
            add('gdp-per-person-maddison', by_iso[c], y, v, MPD)
            if pop := pops.get((c, y)):
                add('gdp-maddison', by_iso[c], y, v * pop * 1000, MPD)

    # Two published tables of Taiwan's DGBAS (2025 Yearbook, tables 39 and 40).
    # Benchmark years only before 2016; do not interpolate.
    for y, millions, pc in [
        (1951, 1197, 154), (1981, 49047, 2720), (1991, 187100, 9125),
        (2001, 299303, 13397), (2011, 483957, 20866), (2016, 543002, 23091),
        (2017, 591734, 25121), (2018, 610744, 25901), (2019, 613453, 25998),
        (2020, 676935, 28705), (2021, 777062, 33111), (2022, 765529, 32827),
        (2023, 757328, 32444), (2024, 801529, 34238), (2025, 922454, 39515),
    ]:
        add('gdp', by_slug['taiwan'], y, millions * 1000000, TAIWAN)
        add('gdp-per-person', by_slug['taiwan'], y, pc, TAIWAN)

    # Census observations whose territories match the historical page. No extrapolation.
    census = [
        ('germany-before-1945', 'https://www.destatis.de/DE/Themen/Querschnitt/Jahrbuch/jb-bevoelkerung.pdf?__blob=publicationFile&v=7#page=4',
         [(1890, 49428000), (1900, 56367000), (1910, 64926000), (1925, 62411000), (1933, 65218000)]),
        ('austria-hungary', 'https://ww1.habsburger.net/en/chapters/masses-people-development-population', [(1910, 51400000)]),
        ('kingdom-of-serbia', 'https://publikacije.stat.gov.rs/G2008/Pdf/G20082002.pdf#page=48', [(1910, 2911701)]),
        ('kingdom-of-montenegro', 'https://nzhistory.govt.nz/war/kingdom-montenegro-facts', [(1914, 436000)]),
        ('ottoman-empire', 'https://md.teyit.org/file/shaw-the-ottoman-census-system.pdf#page=12', [(1914, 18520016)]),
        # 1990 GDR yearbook, p. 1: mid-year population in thousands, rounded at source.
        ('east-germany', 'https://www.gvoon.de/statistisches-jahrbuch-ddr-1990/-3/seite-1-815745.html',
         [(y, v * 1000) for y, v in [(1950,18388),(1955,17944),(1960,17241),(1964,16983),(1965,17020),
           (1970,17058),(1971,17061),(1972,17043),(1973,16980),(1974,16925),(1975,16850),
           (1976,16786),(1977,16765),(1978,16756),(1979,16745),(1980,16737),(1981,16736),
           (1982,16697),(1983,16699),(1984,16671),(1985,16644),(1986,16624),(1987,16641),
           (1988,16666),(1989,16614)]]),
    ]
    for slug, source, values in census:
        for y, v in values:
            add('population', by_slug[slug], y, v, source)
    return out


def fill_series(file: str, candidates: list[dict]) -> list[dict]:
    """Append only missing (place, year) keys. Existing data wins, then input order."""
    path = model.DATA / 'series' / f'{file}.csv'
    old = []
    if path.exists():
        with path.open(encoding='utf-8', newline='') as f:
            old = list(csv.DictReader(f))
    keys = {(r['country'], r['year']) for r in old}
    added = []
    for r in candidates:
        k = r['country'], r['year']
        if k not in keys:
            keys.add(k)
            added.append(r)
    if added:
        with path.open('w', encoding='utf-8', newline='') as f:
            w = csv.DictWriter(f, SERIES, lineterminator='\n')
            w.writeheader()
            w.writerows(sorted(old + added, key=lambda r: (r['country'], r['year'])))
    return added


def add_page_facts(data: dict[str, list[dict]], today: str) -> int:
    """Show a sourced supplemental fact where the page lacks the metric or its newest value.

    Existing rows are untouched. Supplemental estimates carry their own label so a
    later World Bank publication can add the ordinary fact without a merge conflict.
    """
    pages = {p.slug: p for p in model.load_all()}
    changed = set()
    for file, values in data.items():
        if file not in ('population', 'gdp', 'gdp-per-person', 'gdp-maddison', 'gdp-per-person-maddison'):
            continue
        latest = {}
        for r in values:
            slug = r['country']
            if slug not in latest or r['year'] > latest[slug]['year']:
                latest[slug] = r
        section, base, unit = {
            'population': ('Demographics', 'Population', 'people'),
            'gdp': ('Economy', 'GDP', 'US dollars'),
            'gdp-per-person': ('Economy', 'GDP per person', 'US dollars'),
            'gdp-maddison': ('Economy', 'GDP', 'constant 2011 international dollars'),
            'gdp-per-person-maddison': ('Economy', 'GDP per person', 'constant 2011 international dollars'),
        }[file]
        for slug, r in latest.items():
            p = pages[slug]
            rows = p.tables.setdefault(section, [])
            original = next((x for x in rows if x['Fact'] == base), None)
            # For MPD economy, only put a summary on historical states or where GDP is absent.
            if file.endswith('-maddison') and not p.meta.get('to'):
                continue
            if not file.endswith('-maddison') and original and original['Year'] >= r['year']:
                continue
            if r['source'].startswith('https://data.un.org/'):
                suffix, title = ' (UN national accounts)', 'UN Statistics Division: National Accounts Estimates of Main Aggregates'
            elif r['source'] == WPP:
                suffix, title = ' (UN estimate)', 'UN DESA: World Population Prospects 2024, mid-year estimates'
            elif r['source'] == MPD:
                suffix, title = ' (Maddison historical estimate)', 'Maddison Project Database 2023'
            elif r['source'] == TAIWAN:
                suffix, title = ' (DGBAS)', 'Taiwan DGBAS: Statistical Yearbook 2025, tables 39–40'
            else:
                suffix, title = ' (historical census/statistics)', 'Historical census or statistical yearbook: ' + p.name
            fact = base + suffix
            if any(x['Fact'] == fact for x in rows):
                continue
            ref = Ref('historical-' + file, f'{title}: {p.name}', r['source'], '', today, 'feed:historical')
            p.refs[ref.id] = ref
            rows.append(dict(Fact=fact, Value=r['value'], Unit=unit, Year=r['year'], Ref=f'[^{ref.id}]', By=ref.by))
            changed.add(slug)
    for slug in sorted(changed):
        model.save(pages[slug])
    return len(changed)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('mpd', 'wpp', 'gdp', 'per-person'):
        p.add_argument('--' + name, type=Path, required=True)
    p.add_argument('--retrieved', default=date.today().isoformat())
    a = p.parse_args()
    date.fromisoformat(a.retrieved)
    data = import_data(a.mpd, a.wpp, a.gdp, a.per_person, a.retrieved)
    added = {file: fill_series(file, candidates) for file, candidates in data.items()}
    for file, rows in added.items():
        print(f'{file}: {len(rows)} added ({len({r["country"] for r in rows})} places)')
    print(f'{add_page_facts(added, a.retrieved)} pages received supplemental facts')


if __name__ == '__main__':
    main()
