import csv
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from worldviz import build, historical, model


class HistoricalImport(unittest.TestCase):
    def test_existing_rows_win_and_primary_refresh_preserves_gaps(self):
        def row(year, value, source):
            return dict(zip(model.SERIES, ('testland', year, value, source, '2027-01-02')))

        primary = 'https://data.worldbank.org/indicator/SP.POP.TOTL'
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'series').mkdir()
            with mock.patch.object(model, 'DATA', root), mock.patch.object(build, 'DATA', root):
                model.write_series('population', {'testland': {'1960': '300'}}, lambda _: primary, '2026-12-31')
                candidates = [row('1950', '100', historical.WPP),
                              row('1951', '120', historical.WPP),
                              row('1960', '999', historical.WPP)]
                self.assertEqual(len(historical.fill_series('population', candidates)), 2)
                self.assertEqual(historical.fill_series('population', candidates), [])
                model.write_series('population', {'testland': {'1951': '120', '1960': '301'}},
                                   lambda _: primary, '2027-01-03')
                with (root / 'series' / 'population.csv').open() as f:
                    rows = {r['year']: r for r in csv.DictReader(f)}
                self.assertEqual(rows['1950']['source'], historical.WPP)
                self.assertEqual(rows['1951']['source'], primary)
                self.assertEqual(rows['1951']['retrieved'], '2027-01-03')
                self.assertEqual(rows['1960']['value'], '301')
                series = build.series(lambda n: n == 'population')['testland']['population']
                self.assertEqual(series['rows'], [[1950, 100.0], [1951, 120.0], [1960, 301.0]])
                self.assertEqual(series['sources'][1950], [historical.WPP, '2027-01-02'])
                self.assertEqual(series['sources'][1951], [primary, '2027-01-03'])
                self.assertTrue(series['source'].endswith('HISTORICAL-SOURCES.md'))

    def test_former_states_and_boundary_changes(self):
        by_slug = {p.slug: p for p in model.load_all()}
        for slug, code, accepted, rejected in [
            ('czechoslovakia', 'CSK', (1920, 1937, 1946, 1992), (1919, 1938, 1945, 1993)),
            ('soviet-union', 'SUN', (1946, 1990), (1945, 1991)),
            ('yugoslavia', 'YUG', (1920, 1940, 1946, 1990), (1941, 1945, 1991)),
            ('germany', 'DEU', (1991, 2022), (1989, 1990)),
        ]:
            for year in accepted:
                self.assertTrue(historical.years(by_slug[slug], year, code), (slug, year))
            for year in rejected:
                self.assertFalse(historical.years(by_slug[slug], year, code), (slug, year))
