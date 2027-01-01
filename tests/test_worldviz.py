import contextlib
import io
import json
import os
import re
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from worldviz import build, check, due, htmltext, inbox, language, merge, model, nightly, people, review, verify
from worldviz.feeds import factbook, german_states, minerals, parties, party_names, place_names, presidents, trade, wikidata, worldbank
from worldviz.model import Page, Ref, holder, load, load_all, parse, render

PAGE = """---
name: Testland
map: 999
from: 1950
---

# Testland

Some words.[^a]

## Real power

| Name | Office | From | To | Ref | By |
|---|---|---|---|---|---|
| = Head of government |  | 1950 |  | [^a] | agent |

## Head of government

| Name | Office | From | To | Ref | By |
|---|---|---|---|---|---|
| Ann Old | Premier | 1950 | 1990-05-01 | [^w] | feed:wikidata |
| Bo New | Premier | 1990-05-01 |  | [^w] | feed:wikidata |

[^a]: [A book](https://example.org/a) "The premier \\"governs\\"" (checked 2026-01-01 by agent)
[^w]: [Wikidata](https://example.org/w) (checked 2026-01-01 by feed:wikidata)
"""


def page(text=PAGE, path="wiki/countries/testland.md") -> Page:
    return parse(text, Path(path))


def swap(old, new):
    assert old in PAGE
    return page(PAGE.replace(old, new))


class Pages(unittest.TestCase):
    def test_writing_back_changes_nothing(self):
        self.assertEqual(render(page()), PAGE)

    def test_every_real_page_survives_a_round_trip(self):
        for p in load_all():
            self.assertEqual(render(p), p.path.read_text(encoding="utf-8"), p.slug)

    def test_new_sections_take_their_fixed_place(self):
        p = page()
        p.tables["Head of state"] = [{"Name": "C", "Office": "", "From": "1950", "To": "", "Ref": "[^a]", "By": "agent"}]
        t = render(p)
        self.assertLess(t.index("## Real power"), t.index("## Head of state"))
        self.assertLess(t.index("## Head of state"), t.index("## Head of government"))

    def test_real_power_follows_the_office(self):
        self.assertEqual(holder(page(), "Real power", "1980-01-01")["Name"], "Ann Old")
        self.assertEqual(holder(page(), "Real power", "2000-01-01")["Name"], "Bo New")


class Rules(unittest.TestCase):
    def errors(self, p):
        return " ".join(check.check_page(p)[0])

    def test_good_page_passes(self):
        self.assertEqual(check.check_page(page()), ([], []))

    def test_a_fact_without_a_source_is_an_error(self):
        self.assertIn("no source", self.errors(swap("| 1990-05-01 |  | [^w] |", "| 1990-05-01 |  | trust me |")))

    def test_an_undefined_source_is_an_error(self):
        self.assertIn("not defined", self.errors(swap("| 1990-05-01 |  | [^w] |", "| 1990-05-01 |  | [^zz] |")))

    def test_an_agent_source_needs_a_quote(self):
        self.assertIn("needs a quote", self.errors(swap(' "The premier \\"governs\\""', "")))

    def test_bad_dates_and_links(self):
        self.assertIn("not a date", self.errors(swap("| Bo New | Premier | 1990-05-01 |", "| Bo New | Premier | 1990-13-01 |")))
        self.assertIn("in the future", self.errors(swap("| Bo New | Premier | 1990-05-01 |", "| Bo New | Premier | 2999-01-01 |")))
        self.assertIn("https", self.errors(swap("https://example.org/a", "http://example.org/a")))

    def test_unchecked_facts_stay_off_the_map(self):
        p = swap(" (checked 2026-01-01 by agent)", "")
        self.assertEqual(build.rows(p, "Real power"), [])
        self.assertIn("second check", " ".join(check.check_page(p)[1]))

    def test_a_territory_says_who_governs_it_now(self):
        text = """---
name: Isle
map: 998
from: 1950
---

# Isle

## Governed by

| Country | Status | From | To | Ref | By |
|---|---|---|---|---|---|
| Testland | Colony | 1950 |  | [^a] | agent |

[^a]: [A book](https://example.org/a) "Isle is a colony of Testland since 1950" (checked 2026-01-01 by agent)
"""
        isle = lambda t: page(t, "wiki/territories/isle.md")
        self.assertEqual((isle(text).kind, check.check_page(isle(text))[0]), ("territory", []))
        self.assertIn("still in force", " ".join(check.check_page(isle(text.replace("| 1950 |  |", "| 1950 | 1990 |")))[0]))

    def test_the_whole_wiki_passes(self):
        self.assertEqual(check.check_all(load_all())[0], [])


class Merging(unittest.TestCase):
    ref = Ref("w", "Wikidata", "https://example.org/w", "", "2026-02-02", "feed:wikidata")

    def row(self, name, start, end=""):
        return {"Name": name, "Office": "Premier", "From": start, "To": end, "Ref": "[^w]"}

    def test_a_feed_replaces_its_own_rows(self):
        p = page()
        self.assertEqual(merge.merge(p, "Head of government", "wikidata", [self.row("Cy Next", "1950")], [self.ref]), [])
        self.assertEqual([r["Name"] for r in p.tables["Head of government"]], ["Cy Next"])

    def test_a_feed_never_touches_a_persons_row(self):
        p = swap("| Bo New | Premier | 1990-05-01 |  | [^w] | feed:wikidata |", "| Bo New | Premier | 1990-05-01 |  | [^a] | human |")
        said = merge.merge(p, "Head of government", "wikidata", [self.row("Ann Old", "1950", "1990-05-01"), self.row("Wrong", "1991")], [self.ref])
        self.assertEqual([r["Name"] for r in p.tables["Head of government"]], ["Ann Old", "Bo New"])
        self.assertIn("Wrong", said[0])

    def test_an_empty_answer_deletes_nothing(self):
        p = page()
        merge.merge(p, "Head of government", "wikidata", [], [])
        self.assertEqual(len(p.tables["Head of government"]), 2)


class Review(unittest.TestCase):
    def why(self, new):
        return " ".join(review.reasons(page(), new, "2026-06-01"))

    def test_no_change_may_publish(self):
        self.assertEqual(self.why(page()), "")

    def test_a_new_leader_waits(self):
        self.assertIn("Bo New to Eve", self.why(swap("Bo New", "Eve")))

    def test_an_old_date_may_publish(self):
        self.assertEqual(self.why(swap("| 1950 | 1990-05-01 |", "| 1950 | 1990-04-30 |")), "")

    def test_agent_rows_wait(self):
        self.assertIn("agent or a person", self.why(swap("| = Head of government |  | 1950 |", "| = Head of government |  | 1951 |")))

    def test_new_and_removed_pages_wait(self):
        self.assertTrue(review.reasons(None, page(), "2026-06-01"))
        self.assertTrue(review.reasons(page(), None, "2026-06-01"))


class Quotes(unittest.TestCase):
    body = '<p>The <a data-x="a>b">premier</a><sup>[1]</sup> is\nthe <b>head</b> of the government&nbsp;today.</p><script>king rules</script>'

    def found(self, quote):
        return verify.found(Ref("a", "t", "u", quote), self.body)

    def test_quotes(self):
        self.assertTrue(self.found("The premier is the head of the government"))
        self.assertTrue(self.found("The premier ... today."))
        self.assertFalse(self.found("The king is the head"))
        self.assertFalse(self.found("king rules"))
        self.assertFalse(self.found("..."))


class Feeds(unittest.TestCase):
    def test_tables(self):
        t = '<table><tr><th>State</th><th colspan="2">Party</th></tr><tr><td>X</td><td title="a>b"></td><td>Y<br/>Z</td></tr></table>'
        self.assertEqual(htmltext.table_with(t, "State", "Party"), [{"State": "X", "Party": "Y Z"}])
        with self.assertRaises(ValueError):
            htmltext.table_with(t, "Missing")

    def test_seats_must_add_up(self):
        row = {**{k: "-" for k in german_states.FULL}, "Seats (Majority)": "10 (6)", "SPD": "6", "AfD": "3", "Others": "1 (Ind.)"}
        self.assertEqual(german_states.seats(row, "X")[0], ("Social Democratic Party (SPD)", 6))
        with self.assertRaises(ValueError):
            german_states.seats({**row, "SPD": "7"}, "X")

    def test_vandalised_names_are_refused(self):
        self.assertIsNone(wikidata.name({"label": "Some Leader is dead"}))
        self.assertEqual(wikidata.name({"title": "John Smith (politician)", "label": "x"}), "John Smith")

    def test_a_term_that_ends_before_it_starts_is_left_out(self):
        notes = []
        found = [{"title": "Ann Back", "start": "1991-06-06", "sp": "11", "end": "1991-05-27", "ep": "11"}, {"title": "Bo Right", "start": "1992-01-01", "sp": "11"}]
        self.assertEqual([r["Name"] for r in wikidata.tidy(found, page(), notes, "Head of state")], ["Bo Right"])
        self.assertIn("ends before it starts", notes[0])

    def offices(self, one_office, state, government):
        """The two leader tables after a run in which Wikidata lists these (person, from, to)."""
        p = page()
        p.meta.update({"wikidata": "Q1", "one_office": one_office, "from": "1960"})
        p.tables["Head of state"], p.tables["Head of government"] = [], []
        claim = lambda who, a, z: {"rank": "normal", "mainsnak": {"datavalue": {"value": {"id": who}}}, "qualifiers": {
            k: [{"datavalue": {"value": {"time": f"+{d}T00:00:00Z", "precision": 11}}}] for k, d in (("P580", a), ("P582", z)) if d}}
        claims = {"Q1": {"P35": [claim(*x) for x in state], "P6": [claim(*x) for x in government]}}
        called = lambda people: {q: {"title": q, "label": q} for q in people}
        with mock.patch.object(wikidata, "claims_of", return_value=claims), mock.patch.object(wikidata, "names", side_effect=called):
            wikidata.run([p], "2026-12-23")
        return [[(r["Name"], r["From"], r["To"]) for r in p.tables[s]] for s in ("Head of state", "Head of government")]

    def test_one_office_ignores_a_prime_minister_who_does_not_lead(self):
        state = [("Pres", "1970-01-01", "")]
        self.assertEqual(self.offices("yes", state, [("Pm", "1970-01-01", "1980-01-01"), ("Pn", "1980-01-01", "")]), [state, state])

    def test_one_office_from_a_day(self):
        state = [("Queen", "1960-01-01", "1970-01-01"), ("Pres", "1970-01-01", "")]
        got = self.offices("1970-01-01", state, [("Pm", "1960-01-01", "")])
        self.assertEqual(got, [state, [("Pm", "1960-01-01", "1970-01-01"), ("Pres", "1970-01-01", "")]])

    def test_factbook_groups(self):
        self.assertEqual(factbook.groups("Muslim (official) 98.5%, Christian 0.7%, other <0.1% (2020 est.) note: words, more"),
                         ("2020", [("Muslim (official)", "98.5"), ("Christian", "0.7"), ("Other (less than 0.1%)", "")]))

    def test_mineral_share(self):
        r = {"commodity": "Copper", "table": "T", "measure": "Production", "detail": "Mine production", "unit": "thousand metric tons", "year": "2025"}
        got = minerals.pick([{**r, "country": "A", "value": "10"}, {**r, "country": "World total", "detail": "Mine production: rounded", "value": "40"}])
        self.assertEqual((got["A"][0]["Value"], got["A"][0]["World share"]), ("10000", "25.0"))

    def test_trade_sums(self):
        got = trade.add_up(["2024,1,2, 10110,5.0,1\n", "2024,1,3,010120,2.5,\n", "2024,8,9,010120,99,1\n"], {"1"})
        self.assertEqual(dict(got["1", "Exports", "partner"]), {"2": 5.0, "3": 2.5})
        self.assertEqual(dict(got["1", "Exports", "product"]), {"01": 7.5})
        self.assertNotIn(("8", "Exports", "partner"), got)


class TradePartners(unittest.TestCase):
    def test_partners_are_called_what_their_pages_are_called(self):
        codes = [dict(zip(("country_code", "country_name", "country_iso3"), c)) for c in (
            ("384", "C\u00c3\u00b4te d'Ivoire", "CIV"), ("999", "Rep. of Testland", "TST"), ("998", "Testland (...1990)", "TST"), ("4", "Cura\u00e7ao", "CUW"))]
        p = page()
        p.meta["iso3"] = "TST"
        self.assertEqual(trade.partner_names(codes, [p]), {"384": "Côte d'Ivoire", "999": "Testland", "998": "Testland (...1990)", "4": "Curaçao"})

    def test_no_page_has_letters_that_were_encoded_twice(self):
        broken = {r["Name"] for p in load_all() for r in p.tables.get("Trade", []) if trade.legible(r["Name"]) != r["Name"]}
        self.assertEqual(broken, set())


class WorldBankIndicators(unittest.TestCase):
    def test_new_indicators_are_routed_to_the_right_map_data(self):
        names = {file: section for file, _, section, _, _ in worldbank.WANTED}
        self.assertEqual(len(names), len(worldbank.WANTED))
        self.assertEqual(set(build.PEOPLE), {file for file, section in names.items() if section == "Demographics"})
        self.assertIn("population-density", build.PEOPLE)
        self.assertIn("infant-mortality", build.PEOPLE)
        self.assertIn("literacy", build.PEOPLE)
        self.assertNotIn("gdp-per-person-ppp", build.PEOPLE)
        self.assertEqual(names["energy-electricity-access"], "Energy")

    def test_new_indicator_keeps_zero_and_omits_missing_or_pre_state_years(self):
        p = page()
        p.meta.update({"iso2": "TL", "iso3": "TST", "from": "2000"})
        wanted = [r for r in worldbank.WANTED if r[0] == "poverty"]
        reply = [{"pages": 1}, [
            {"countryiso3code": "TST", "date": "1999", "value": 20},
            {"countryiso3code": "TST", "date": "2022", "value": 2.45},
            {"countryiso3code": "TST", "date": "2023", "value": 0},
            {"countryiso3code": "TST", "date": "2024", "value": None},
        ]]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "series").mkdir()
            with mock.patch.object(model, "DATA", root), mock.patch.object(build, "DATA", root), \
                    mock.patch.object(worldbank, "WANTED", wanted), mock.patch.object(worldbank, "get_json", return_value=reply):
                self.assertEqual(worldbank.run([p], "2026-12-28"), [])
                row = p.tables["Economy"][0]
                self.assertEqual((row["Year"], row["Value"], row["By"]), ("2023", "0", "feed:worldbank"))
                ref = p.refs["worldbank-poverty"]
                self.assertEqual(ref.url, "https://data.worldbank.org/indicator/SI.POV.DDAY?locations=TL")
                self.assertEqual(ref.checked, "2026-12-28")
                series = build.series(lambda n: n == "poverty")["testland"]["poverty"]
                self.assertEqual(series["rows"], [[2022, 2.45], [2023, 0.0]])
                self.assertEqual(series["source"], ref.url)
                self.assertEqual(series["retrieved"], ref.checked)
                self.assertEqual(check.check_series(root / "series"), [])

    def test_impossible_debt_is_left_out(self):
        p = page()
        p.meta.update({"iso3": "TST", "from": "2000"})
        wanted = [r for r in worldbank.WANTED if r[0] == "government-debt"]
        values = {"2020": 60, "2021": 1220628, "2022": -0.24}
        reply = [{"pages": 1}, [{"countryiso3code": "TST", "date": y, "value": v} for y, v in values.items()]]
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "series").mkdir()
            with mock.patch.object(model, "DATA", Path(tmp)), mock.patch.object(worldbank, "WANTED", wanted), \
                    mock.patch.object(worldbank, "get_json", return_value=reply):
                worldbank.run([p], "2026-12-28")
        self.assertEqual([(r["Year"], r["Value"]) for r in p.tables["Economy"] if r["By"] == "feed:worldbank"], [("2020", "60")])


class Presidents(unittest.TestCase):
    """Who won: only people who then held the office count."""

    def land(self, *terms):
        p = page()
        p.tables["Head of state"] = [{"Name": n, "Office": "President", "From": a, "To": z, "Ref": "[^w]", "By": "feed:wikidata"} for n, a, z in terms]
        return p

    def won(self, p, *found):
        return [(r["Date"], r["Winner"]) for r in presidents.winners(p, list(found), [])]

    def test_two_separate_terms_are_two_wins(self):
        p = self.land(("Ann", "2017-01-20", "2021-01-20"), ("Bo", "2021-01-20", "2025-01-20"), ("Ann", "2025-01-20", ""))
        self.assertEqual(self.won(p, ("2016-11-08", "Ann"), ("2016-11-08", "Vice"), ("2020-11-03", "Bo"), ("2024-11-05", "Ann")),
                         [("2016-11-08", "Ann"), ("2020-11-03", "Bo"), ("2024-11-05", "Ann")])

    def test_the_round_that_decided_counts(self):
        p = self.land(("Ann", "2017-01-26", ""))
        self.assertEqual(self.won(p, ("2016-05-22", "Ann"), ("2016-12-04", "Ann"), ("2022-10-09", "Ann")), [("2016-12-04", "Ann"), ("2022-10-09", "Ann")])

    def test_a_winner_who_never_took_office_is_left_out(self):
        self.assertEqual(self.won(self.land(("Ann", "2010-01-01", "")), ("2009-11-01", "Bo")), [])

    def test_the_feed_does_not_repeat_an_election_a_person_wrote_down(self):
        p = self.land(("Ann", "2015-02-03", ""))
        p.meta["wikidata"] = "Q1"
        p.tables["Presidential elections"] = [{"Date": "2022-01-29", "Winner": "Ann", "Ref": "[^a]", "By": "agent"}]
        with mock.patch.object(presidents, "asked", return_value=({"Q1": [["2022-01-24", "Q2"], ["2015-01-31", "Q2"]]}, "2026-02-02")), mock.patch.object(presidents, "name", return_value="Ann"), \
                mock.patch.object(presidents, "KNOWN", mock.Mock(exists=lambda: True, read_text=lambda **k: '{"Q2": ["Ann", "Ann"]}')):
            presidents.run([p], "2026-02-02")
        self.assertEqual([r["Date"] for r in p.tables["Presidential elections"]], ["2015-01-31", "2022-01-29"])

    def test_a_new_winner_waits_for_the_owner(self):
        p = page()
        p.tables["Presidential elections"] = [{"Date": "2025-01-01", "Winner": "Bo New", "Ref": "[^w]", "By": "feed:presidents"}]
        self.assertIn("winner of a presidential election", " ".join(review.reasons(page(), p, "2026-06-01")))


class Parties(unittest.TestCase):
    TERM = [{"from": "2020-01-01", "to": ""}]

    def m(self, party, start="", end="", best=False):
        return {"party": party, "from": start, "to": end, "best": best}

    def names(self, *member):
        use, unclear = parties.during(self.TERM, list(member))
        return [m["party"] for m in use], unclear

    def test_only_the_time_in_office_counts(self):
        self.assertEqual(self.names(self.m("Old", "1990", "2005"), self.m("New", "2005")), (["New"], False))

    def test_changing_party_in_office_keeps_both(self):
        self.assertEqual(self.names(self.m("A", "2001", "2022-05-01"), self.m("B", "2022-05-01")), (["A", "B"], False))

    def test_two_at_once_are_left_out_unless_one_is_preferred_or_dated(self):
        self.assertEqual(self.names(self.m("A"), self.m("B")), ([], True))
        self.assertEqual(self.names(self.m("A"), self.m("B", best=True)), (["B"], False))
        self.assertEqual(self.names(self.m("A"), self.m("B", "2001")), (["B"], False))

    def test_a_party_may_have_a_number_in_its_name(self):
        self.assertEqual(parties.party_name({"title": "Democrats 66"}), "Democrats 66")
        self.assertIsNone(parties.party_name({"title": "x <b> is gay"}))

    def test_a_persons_row_replaces_wikidatas(self):
        p = page()
        p.meta["wikidata"] = "Q1"
        p.tables["Leaders' parties"] = [{"Name": "Bo New", "Party": "Independent", "From": "2016", "To": "", "Ref": "[^a]", "By": "agent"}]
        with mock.patch.object(parties, "asked", return_value=({"Q2": [self.m("Q3")]}, "2026-02-02")), mock.patch.object(parties, "names", return_value={"Q3": {"title": "Greens"}}), \
                mock.patch.object(people, "KNOWN", mock.Mock(exists=lambda: True, read_text=lambda **k: '{"Q2": ["Bo New", "Bo New"]}')):
            parties.run([p], "2026-02-02")
        self.assertEqual([r["Party"] for r in p.tables["Leaders' parties"]], ["Independent"])

    def test_a_position_is_one_of_the_words(self):
        p = page()
        for word, good in (("centre to centre-left", True), ("moderate", False)):
            p.tables["Party positions"] = [{"Party": "A", "Position": word, "Ref": "[^a]", "By": "agent"}]
            self.assertEqual(any("Position" in e for e in check.check_page(p)[0]), not good)


class Inbox(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        pages = [parse(PAGE, Path(f"wiki/countries/{s}.md")) for s in ("aland", "bland")]
        self.box = inbox.Box(Path(self.tmp.name) / "items.json", pages)
        self.token = "a-long-enough-token"
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), inbox.handler(self.box, self.token, False))
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.server.server_port}/inbox/"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.tmp.cleanup()

    def post(self, what, data, kind="application/json", **headers):
        body = json.dumps(data).encode() if kind == "application/json" else data.encode()

        class Stay(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, *a):
                return None
        try:
            with urllib.request.build_opener(Stay).open(urllib.request.Request(self.url + what, body, {"Content-Type": kind, **headers})) as r:
                return r.status, r.headers
        except urllib.error.HTTPError as e:
            e.close()
            return e.code, e.headers

    def test_with_a_shared_key_only_the_website_is_answered(self):
        self.server.RequestHandlerClass = inbox.handler(self.box, self.token, False, "a-long-shared-key")
        flag = {"page": "aland", "what": "x", "why": "this is wrong"}
        self.assertEqual(self.post("flag", flag)[0], 404)
        self.assertEqual(self.post("flag", flag, **{"X-Worldviz-Key": "wrong"})[0], 404)
        key = {"X-Worldviz-Key": "a-long-shared-key"}
        for n in range(inbox.PER_HOUR):
            self.assertEqual(self.post("flag", {**flag, "why": f"wrong number {n}"}, **key, **{"X-Worldviz-Visitor": "192.0.2.1"})[0], 200)
        self.assertEqual(self.post("flag", flag, **key, **{"X-Worldviz-Visitor": "192.0.2.1"})[0], 429)
        self.assertEqual(self.post("flag", flag, **key, **{"X-Worldviz-Visitor": "192.0.2.2"})[0], 200)

    def test_flag_is_kept(self):
        self.assertEqual(self.post("flag", {"page": "aland", "what": "GDP", "why": "wrong year"})[0], 200)
        self.assertEqual([(i["page"], i["state"]) for i in self.box.items()], [("aland", "new")])

    def test_nonsense_is_refused(self):
        self.assertEqual(self.post("flag", {"page": "../etc", "what": "", "why": "hello there"})[0], 400)
        self.assertEqual(self.post("flag", ["x"])[0], 400)
        self.assertEqual(self.post("flag", {"page": "aland", "what": "", "why": "x" * 5000})[0], 413)
        self.assertEqual(self.post("flag", "page=aland", "application/x-www-form-urlencoded")[0], 415)
        self.assertEqual(self.post("relation", {"a": "aland", "b": "aland"})[0], 400)
        self.assertEqual(self.box.items(), [])

    def test_bots_fill_the_hidden_field(self):
        self.assertEqual(self.post("flag", {"page": "aland", "what": "", "why": "buy now", "website": "spam"})[0], 200)
        self.assertEqual(self.box.items(), [])

    def test_the_same_pair_is_one_item(self):
        self.post("relation", {"a": "aland", "b": "bland"})
        self.post("relation", {"a": "bland", "b": "aland"})
        self.assertEqual([(i["a"], i["b"], i["count"]) for i in self.box.items()], [("aland", "bland", 2)])

    def test_limit_for_one_visitor(self):
        codes = [self.post("flag", {"page": "aland", "what": "", "why": f"reason {n}"})[0] for n in range(inbox.PER_HOUR + 1)]
        self.assertEqual(codes[-2:], [200, 429])

    def test_only_the_owner_sees_and_decides(self):
        self.post("flag", {"page": "aland", "what": "<b>x</b>", "why": "<script>alert(1)</script>"})
        with urllib.request.urlopen(self.url) as r:
            self.assertIn("Password", r.read().decode())
        id = self.box.items()[0]["id"]
        form = "application/x-www-form-urlencoded"
        self.assertEqual(self.post("act", f"id={id}&state=accepted", form)[0], 403)
        self.assertEqual(self.post("login", "token=wrong", form)[0], 403)
        code, headers = self.post("login", f"token={self.token}", form)
        self.assertEqual(code, 303)
        cookie = {"Cookie": headers["Set-Cookie"].split(";")[0]}
        with urllib.request.urlopen(urllib.request.Request(self.url, headers=cookie)) as r:
            text = r.read().decode()
        self.assertNotIn("<script>", text)
        key = text.split('name="key" value="')[1].split('"')[0]
        self.assertEqual(self.post("act", f"id={id}&state=accepted", form, **cookie)[0], 403)  # a form from elsewhere lacks the key
        self.assertEqual(self.post("act", f"id={id}&state=accepted&key={key}", form, **cookie)[0], 303)
        self.assertEqual(self.box.items()[0]["state"], "accepted")


class Building(unittest.TestCase):
    def test_visitors_text_and_page_text_are_escaped(self):
        self.assertIn("&lt;script&gt;", build.body(swap("Some words.", "<script>x</script>")))

    def test_links_only_go_to_the_web_or_this_site(self):
        self.assertNotIn("href=\"javascript", build.body(swap("Some words.", "[x](javascript:alert)")))

    def test_a_data_file_gets_a_new_name_only_when_it_changes(self):
        with tempfile.TemporaryDirectory() as tmp:
            def names(text):
                folder = Path(tmp) / str(len(list(Path(tmp).iterdir())))
                (folder / "regions").mkdir(parents=True)
                (folder / "leaders.json").write_text(text)
                (folder / "regions/germany.json").write_text("{}")
                found = build.name_by_content(folder)
                for name, mark in found.items():
                    self.assertTrue((folder / f"{name}.{mark}.json").exists(), name)
                return found
            first, same, other = names("1"), names("1"), names("2")
        self.assertEqual(sorted(first), ["leaders", "regions/germany"])
        self.assertEqual(first, same)
        self.assertNotEqual(first["leaders"], other["leaders"])
        self.assertEqual(first["regions/germany"], other["regions/germany"])


class Reading(unittest.TestCase):
    """What a visitor sees on a wiki page."""

    def test_sources_are_behind_one_sign_and_the_newest_comes_first(self):
        out = build.body(page())
        self.assertNotIn("<th>Ref</th>", out)
        self.assertNotIn("feed:wikidata</td>", out)
        self.assertIn('data-src="w" data-by="feed:wikidata"', out)
        self.assertLess(out.index("Bo New</td>"), out.index("Ann Old</td>"))
        self.assertIn("Whoever is head of government, now Bo New", out)

    def test_every_sign_leads_to_a_source_on_the_page(self):
        cfg = {"wiki_url": "/wiki/", "map_url": "/", "files": "/wiki/", "source_url": ""}
        for p in load_all():
            html = build.article(p, cfg, [], [])
            ids = set(re.findall(r'id="([^"]+)"', html))
            self.assertLessEqual({f"src-{i}" for s in re.findall(r'data-src="([^"]+)"', html) for i in s.split()}, ids, p.slug)

    def test_what_the_search_finds_is_on_the_page_it_leads_to(self):
        pages = load_all()
        cfg = {"wiki_url": "/wiki/", "map_url": "/", "files": "/wiki/", "source_url": ""}
        found = build.index(pages, cfg)
        ids = [set(re.findall(r'id="([^"]+)"', build.article(p, cfg, [], []))) for p in pages]
        self.assertGreater(len(found["facts"]), 1000)
        self.assertEqual([f for f in found["facts"] if f[3] not in ids[f[0]]], [])

    def test_countries_are_sorted_into_parts_of_the_world(self):
        part = lambda **meta: build.area(Page(Path("wiki/countries/x.md"), {"name": "X", **meta}, []))
        self.assertEqual([part(map=n) for n in ("2", "55", "70", "140", "380", "651", "640", "920")],
                         ["North America", "Caribbean", "Mexico and Central America", "South America", "Europe", "Africa", "Asia", "Oceania"])
        self.assertEqual(part(map="365", to="1991-12-26"), "Former states")


class Order(unittest.TestCase):
    def test_a_run_without_news_changes_nothing_when_feeds_share_a_table(self):
        p = page()
        ref = lambda f: Ref(f, f, "https://example.org/", "", "2026-01-01", f"feed:{f}")
        row = lambda n, f: {"Resource": n, "Value": "1", "Unit": "t", "World share": "", "Year": "2025", "Ref": f"[^{f}]"}
        for f in ("one", "two"):
            merge.merge(p, "Resources", f, [row(f + "-a", f), row(f + "-b", f)], [ref(f)])
        before = render(p)
        merge.merge(p, "Resources", "one", [row("one-a", "one"), row("one-b", "one")], [ref("one")])
        self.assertEqual(render(p), before)


class FactbookGroups(unittest.TestCase):
    def test_every_group_is_kept(self):
        from worldviz.feeds.factbook import groups
        long = "Christian 80.8% (overwhelmingly Roman Catholic with very small groups of Jehovah's Witnesses and Protestants and others), Muslim 4.9% (2020 est.)"
        self.assertEqual(groups(long), ("2020", [("Christian", "80.8"), ("Muslim", "4.9")]))
        self.assertEqual(groups("Orthodox (includes " + "one (A), " * 20 + "two (B)), Roman Catholic")[1][0], ("Orthodox", ""))

    def test_only_an_exact_share_of_the_whole_is_a_number(self):
        from worldviz.feeds.factbook import groups
        self.assertEqual(groups("Muslim 95-98% (Shia 61-64%), folk .06%, Jewish <1%")[1], [("Muslim (Shia 61-64%) (95-98%)", ""), ("Folk", "0.06"), ("Jewish (less than 1%)", "")])
        self.assertEqual(groups("Muslim (official; 90% Sunni)")[1], [("Muslim (official; 90% Sunni)", "")])


class FactbookFigures(unittest.TestCase):
    def test_soldiers_keep_their_range(self):
        self.assertEqual(factbook.soldiers("approximately 40-50,000 active personnel (2025)"), ("40000-50000", "2025"))
        self.assertEqual(factbook.soldiers("estimated 850,000-1 million active troops (2025)"), ("850000-1000000", "2025"))
        self.assertIsNone(factbook.soldiers("authorized 9,000 active personnel (2025)"))

    def test_a_yearly_figure_needs_a_year_that_is_not_too_old(self):
        self.assertEqual(factbook.years({"a 2024": {"text": "2.5% of GDP (2024 est.)"}, "a 2010": {"text": "1% of GDP (2010 est.)"}}), {"2024": "2.5"})

    def test_a_capital_keeps_what_it_is_for(self):
        self.assertEqual(factbook.capital("Washington, D.C."), "Washington D.C.")


class ByHand(unittest.TestCase):
    def test_a_feed_never_half_fills_a_parliament(self):
        p = page()
        row = lambda party, start, by: {"Chamber": "House", "Party": party, "Seats": "5", "From": start, "To": "", "Ref": "[^a]", "By": by}
        p.tables["Parliament"] = [row("Reds", "2025", "agent")]
        merge.merge(p, "Parliament", "x", [row("Blues", "2026-01-01", "feed:x")], [])
        self.assertEqual([r["Party"] for r in p.tables["Parliament"]], ["Reds"])

    def test_a_checked_row_reaches_the_map_and_an_unchecked_one_does_not(self):
        p = page()
        p.tables["Defence"] = [{"Fact": "Military spending", "Value": "4.5", "Unit": "", "Year": "2025", "Ref": "[^a]", "By": "agent"}]
        self.assertEqual(build.by_hand([p]), {"military-spending": [("testland", 2025, 4.5, "https://example.org/a", "2026-01-01")]})
        p.refs["a"].checked = ""
        self.assertEqual(build.by_hand([p]), {})

    def test_an_own_figure_replaces_that_year(self):
        own = {"gdp": [("sweden", 2020, 1.0, "https://example.org/", "2026-01-01")]}
        rows = dict(build.series(lambda n: n == "gdp", own)["sweden"]["gdp"]["rows"])
        self.assertEqual(rows[2020], 1.0)
        self.assertGreater(rows[2019], 1e11)

    def test_only_known_groups_are_accepted(self):
        p = page()
        p.tables["Memberships"] = [{"Group": "Club", "Note": "", "From": "2000", "To": "", "Ref": "[^a]", "By": "agent"}]
        self.assertTrue(any("'Group'" in e for e in check.check_page(p)[0]))


class Nightly(unittest.TestCase):
    """The real pages in a throwaway repository, with a made-up update."""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        for d in ("wiki", "review"):
            shutil.copytree(model.ROOT / d, self.dir / d)
        for target, value in (("worldviz.review.ROOT", self.dir), ("worldviz.nightly.ROOT", self.dir), ("worldviz.nightly.LAST", self.dir / "review" / "last-run.json")):
            p = mock.patch(target, value)
            p.start()
            self.addCleanup(p.stop)
        self.report = self.dir.parent / f"{self.dir.name}.json"
        self.addCleanup(self.report.unlink, missing_ok=True)
        p = mock.patch.dict(os.environ, {"WORLDVIZ_REPORT": str(self.report), **{f"GIT_{w}_{k}": "t@example.org" for w in ("AUTHOR", "COMMITTER") for k in ("NAME", "EMAIL")}})
        p.start()
        self.addCleanup(p.stop)
        nightly.do("init", "-q", "-b", "main")
        nightly.commit("start")
        self.sweden, self.norway = (self.dir / f"wiki/countries/{c}.md" for c in ("sweden", "norway"))
        self.leader = next(r["Name"] for r in load(self.sweden).tables["Head of government"] if not r["To"])
        self.was = self.sweden.read_text(encoding="utf-8")

    def update(self):
        self.sweden.write_text(self.was.replace(self.leader, "Someone New"), encoding="utf-8")
        self.norway.write_text(self.norway.read_text(encoding="utf-8") + "\n", encoding="utf-8")
        return 0

    def test_a_new_leader_waits_and_the_rest_is_published(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(nightly.run(self.update, lambda: 0), 0)
        self.assertEqual(self.sweden.read_text(encoding="utf-8"), self.was)
        self.assertIn("norway", nightly.do("show", "--stat", "main"))
        self.assertIn("Someone New", nightly.do("show", "waiting:wiki/countries/sweden.md"))
        self.assertIn("Someone New", json.loads(self.report.read_text())["why"])

    def test_only_the_changes_that_were_approved_are_merged(self):
        with contextlib.redirect_stdout(io.StringIO()):
            nightly.run(self.update, lambda: 0)
            id = json.loads(self.report.read_text())["id"]
            self.assertEqual(nightly.approve("0123456789"), 1)
            self.assertEqual(nightly.approve("--help"), 1)
            self.assertEqual(self.sweden.read_text(encoding="utf-8"), self.was)
            self.assertEqual(nightly.approve(id), 0)
        self.assertIn("Someone New", self.sweden.read_text(encoding="utf-8"))

    def test_the_same_changes_keep_their_id_on_another_day(self):
        a = "+| Someone | 2026 |\n+[^a]: [T](https://x.org) (checked 2026-12-23 by feed:wikidata)"
        self.assertEqual(nightly.identity(a), nightly.identity(a.replace("12-23", "12-24")))
        self.assertNotEqual(nightly.identity(a), nightly.identity(a.replace("Someone", "Another")))

    def test_nothing_is_committed_when_a_rule_is_broken(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(nightly.run(self.update, lambda: 1), 1)
        self.assertEqual(nightly.do("rev-list", "--count", "HEAD").strip(), "1")

    def test_a_database_that_stays_silent_is_reported(self):
        nightly.note(["one", "two"], [], "2026-01-01")
        nightly.note(["one", "two"], ["two"], "2026-01-20")
        self.assertEqual(nightly.silent("2026-01-20"), ["two has not answered since 2026-01-01"])


class Due(unittest.TestCase):
    def test_sources_without_a_second_check_come_first_and_then_the_oldest(self):
        p = page()
        p.refs = {i: Ref(i, i, "https://example.org/", quote, day, "agent") for i, quote, day in (("new", "q", "2026-03-01"), ("old", "q", "2026-01-01"), ("never", "q", ""), ("feed", "", ""))}
        p.refs["feed-quoted"] = Ref("feed-quoted", "x", "https://example.org/", "q", "2025-01-01", "feed:x")
        self.assertEqual([r.id for _, r in due.sources([p])], ["never", "old", "new"])

    def test_every_page_gets_its_turn(self):
        pages = [Page(Path(f"wiki/countries/{c}.md"), {}, []) for c in "abcde"]
        days = [f"2026-01-{d:02}" for d in (5, 12, 19)]
        self.assertEqual({p.slug for d in days for p in due.turn(pages, d, 2)}, set("abcde"))

    def test_only_key_countries_that_still_exist_are_listed(self):
        p = page()
        p.path = Path("wiki/countries/testland.md")
        self.assertIn("Head of government", [x[1] for x in due.offices([p], ["999"], "2026-01-01")])
        self.assertEqual(due.offices([p], ["1"], "2026-01-01"), [])
        p.meta["to"] = "1991"
        self.assertEqual(due.offices([p], ["999"], "2026-01-01"), [])


class People(unittest.TestCase):
    FACTS = [{"id": "Q2", "born": "1940", "born in": "Town", "died": "", "retrieved": "2026-01-01", "by": "feed:wikidata"}]

    def files(self, **given):
        return mock.patch.multiple(people, read=lambda f, home=None: given.get(f[:-4], []), everyone=lambda pages: {("testland", "Bo New"): "Q2"})

    def test_only_free_photos_with_somebody_to_credit(self):
        for licence, author, fine in (("CC BY-SA 4.0", "Ann", True), ("CC BY 3.0 de", "Ann", True), ("CC BY-SA 4.0", "", False), ("Public domain", "", True), ("CC BY-NC 4.0", "Ann", False), ("Fair use", "Ann", False), ("", "Ann", False)):
            self.assertEqual(people.usable({"licence": licence, "author": author}), fine, licence)

    def test_a_file_without_a_known_licence_is_not_used(self):
        answer = {"query": {"pages": [{"title": "File:A.jpg", "imageinfo": [{"thumburl": "https://upload.wikimedia.org/a.jpg", "extmetadata": []}]}]}}
        with mock.patch.object(people, "get_json", return_value=answer):
            self.assertFalse(people.usable(people.licences(["A.jpg"])["A.jpg"]))

    def test_the_credit_is_a_name(self):
        for text, name in (("Unknown author Unknown author", "Unknown author"), ("A_b_1.jpg : Steiner, Egon derivative work: Roy 12 ( talk )", "Steiner, Egon; changed by Roy 12"), ("Ann Lee, ann@example.org", "Ann Lee")):
            self.assertEqual(people.person(text), name)

    def test_answers_that_differ_are_not_used(self):
        self.assertEqual((people.one({"1940"}), people.one({"1940", "1941"}), people.one(set())), ("1940", "", ""))

    def test_an_office_held_after_death_looks_wrong(self):
        with self.files(facts=[{**self.FACTS[0], "died": "1980"}]):
            wrong, odd = people.check([page()], Path("/nowhere"))
        self.assertEqual(wrong, [])
        self.assertIn("Bo New", odd[0])

    def test_a_leader_page_holds_each_office_once_and_its_sources(self):
        with self.files(facts=self.FACTS):
            (l,) = build.leaders([page()])
        self.assertEqual([(o["from"], o["as"]) for o in l["offices"]], [("1990-05-01", ["Real power", "Head of government"])])
        shown = build.leader_page(l, {"wiki_url": "/wiki/", "files": "/wiki/"})
        for x in ("1940", "Town", "https://www.wikidata.org/wiki/Q2", "https://example.org/a", "https://example.org/w"):
            self.assertIn(x, shown)
        self.assertNotIn("<img", shown)


class PartyNames(unittest.TestCase):
    ENTRY = {"title": {"sv": "Moderaterna (Sverige)", "fi": "Maltillinen kokoomus"}, "native": {"sv": "Moderata samlingspartiet"}, "label": {"en": "Moderate Party", "sv": "Moderaterna"}}

    def test_a_party_is_found_only_when_one_entry_fits(self):
        found = {"Q1": {"Liberal Party of Canada"}, "Q2": {"Green Party"}, "Q3": {"Green Party"}}
        self.assertEqual(party_names.choose("Liberal Party (LPC)", "Canada", found), "Q1")
        self.assertEqual(party_names.choose("Green Party", "Canada", found), "")
        self.assertEqual(party_names.choose("Liberal Democrats", "Canada", found), "")

    def test_the_language_is_the_countrys_unless_the_entry_says_otherwise(self):
        self.assertEqual(party_names.called(self.ENTRY, "sv"), [("sv", "Moderaterna")])
        self.assertEqual(party_names.called(self.ENTRY, "fi sv?"), [("sv", "Moderaterna")])
        self.assertEqual(party_names.called({"title": {"fr": "Les Verts", "de": "Grüne"}}, "de+fr"), [("de", "Grüne"), ("fr", "Les Verts")])
        self.assertEqual(party_names.called({"title": {"fr": "Les Verts"}}, "nl? fr?"), [])

    def test_a_name_in_the_wrong_letters_is_refused(self):
        self.assertEqual(party_names.called({"title": {"el": "New Democracy"}, "label": {"el": "Νέα Δημοκρατία"}}, "el"), [("el", "Νέα Δημοκρατία")])

    def test_marks_and_additions(self):
        self.assertEqual(party_names.tidy('"Кыргызстан" партиясы'), '"Кыргызстан" партиясы')
        self.assertEqual(party_names.tidy("«Голос»"), "Голос")
        entry = {"title": {"hi": "भारतीय पार्टी (मार्क्सवादी)"}, "label": {"en": "Party of India (Marxist)"}}
        self.assertEqual(party_names.called(entry, "hi"), [("hi", "भारतीय पार्टी (मार्क्सवादी)")])

    def run_feed(self, p, title):
        """One run for a page whose party is known, with this title on Wikipedia."""
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(party_names, IDS=Path(d) / "ids.csv", KEPT=Path(d) / "names.json", LANGUAGES={"testland": "sv"}), \
                mock.patch.object(party_names, "leaders_ids", return_value={("testland", "Moderate Party"): "Q1"}), \
                mock.patch.object(party_names, "ask", return_value=[{"p": ("x/Q1", ""), "k": ("title", ""), "v": (title, "sv")}]):
            return party_names.run([p], "2026-12-30")

    def test_a_new_title_does_not_rename_a_party_by_itself(self):
        p = page(PAGE.replace("[^a]: [A book]", """## Leaders' parties

| Name | Party | From | To | Ref | By |
|---|---|---|---|---|---|
| Bo New | Moderate Party |  |  | [^a] | agent |

[^a]: [A book]"""))
        self.run_feed(p, "Moderaterna")
        self.assertEqual([r["Original name"] for r in p.tables["Party names"]], ["Moderaterna"])
        notes = self.run_feed(p, "Nya Moderaterna")
        self.assertEqual([r["Original name"] for r in p.tables["Party names"]], ["Moderaterna"])
        self.assertTrue(any("Nya Moderaterna" in n for n in notes))
        shown = build.table(p, "Leaders' parties", model.TABLES["Leaders' parties"], [list(r.values()) for r in p.tables["Leaders' parties"]])
        self.assertIn('Moderate Party <small lang="sv" dir="auto">Moderaterna</small>', shown)
        self.assertIn("a wikidata-party-names", shown)


class PlaceNames(unittest.TestCase):
    def run_feed(self, p, titles):
        with tempfile.TemporaryDirectory() as d, mock.patch.multiple(place_names, KEPT=Path(d) / "names.json", LANGUAGES={"testland": "be ru sv"}, ENTRIES={"testland": "Q1"}), \
                mock.patch.object(party_names, "ask", return_value=[{"p": ("x/Q1", ""), "k": ("title", ""), "v": (t, lang)} for lang, t in titles.items()]):
            return place_names.run([p], "2026-12-30")

    def test_names_are_listed_unless_they_are_the_pages_own(self):
        p = page()
        self.run_feed(p, {"be": "Тэст", "ru": "Тэст", "sv": "testland"})
        self.assertEqual([(r["Original name"], r["Language"]) for r in p.tables["Names"]], [("Тэст", "Belarusian"), ("Тэст", "Russian")])
        self.assertEqual(build.own_line(p).count("Тэст"), 1)
        self.assertIn("Belarusian and Russian", build.own_line(p))
        p = parse(render(p), p.path)
        self.assertNotIn("Тэст", build.body(p))
        notes = self.run_feed(p, {"be": "Новы", "ru": "Тэст"})
        self.assertEqual(p.tables["Names"][0]["Original name"], "Тэст")
        self.assertTrue(any("Новы" in n for n in notes))

    def test_a_zulu_prefix_stays_small(self):
        self.assertEqual(party_names.called({"title": {"zu": "INingizimu Afrika"}}, "zu"), [("zu", "iNingizimu Afrika")])

    def test_sinhala_gets_its_joiner_back(self):
        self.assertEqual(party_names.tidy("\u0dc1\u0dca\u0dbb\u0dd3"), "\u0dc1\u0dca\u200d\u0dbb\u0dd3")


class InSwedish(unittest.TestCase):
    ROWS = [("office", "", "Premier", "premiärminister"), ("office", "testland", "Premier", "statsminister"), ("place", "", "Testland", "Provland"),
            ("language", "", "Persian", "persiska"), ("common", "", "official", "officiellt"), ("religion", "", "Muslim", "muslimer")]

    def setUp(self):
        self.sv = language.Swedish([dict(zip(("kind", "page", "english", "swedish"), r)) for r in self.ROWS])

    def test_a_page_can_have_its_own_word(self):
        self.assertEqual((self.sv.word("office", "Premier", "testland"), self.sv.word("office", "Premier", "other")), ("statsminister", "premiärminister"))
        words = language.for_map(self.sv, [page()])
        self.assertEqual(words["office"]["testland|Premier"], "statsminister")
        self.assertEqual(words["place"]["Testland"], "Provland")

    def test_what_has_no_swedish_word_stays_as_it_is(self):
        self.assertEqual(self.sv.word("office", "Doge"), "Doge")
        self.assertIn(("office", "Doge"), self.sv.missing)

    def test_groups_numbers_and_order(self):
        self.assertEqual(self.sv.word("religion", "Muslim (official)"), "Muslimer (officiellt)")
        self.assertEqual(self.sv.word("religion", "Muslim (unknown words)"), "Muslimer (unknown words)")
        self.assertEqual((self.sv.word("language", "Persian"), self.sv.spoken("Persian")), ("Persiska", "persiska"))
        self.assertEqual((self.sv.number("1,234.5"), self.sv.number("2026-12-30"), self.sv.percent("5")), ("1\u00a0234,5", "2026-12-30", "5\u00a0%"))
        self.assertEqual(sorted(["Öland", "Åland", "Zambia", "Élan", "Ärla"], key=self.sv.order), ["Élan", "Zambia", "Åland", "Ärla", "Öland"])

    def test_the_word_lists_are_well_formed(self):
        self.assertEqual(language.check(), [])
        row = {"kind": "text", "page": "", "english": "since {date}", "swedish": "sedan", "by": "agent"}
        self.assertEqual(len(language.check([row, row])), 3)

    def test_every_text_of_the_wiki_is_there(self):
        used = set(re.findall(r'say\.text\("([^"]+)"', Path(build.__file__).read_text(encoding="utf-8")))
        have = {r["english"] for r in language.read() if r["kind"] == "text"}
        self.assertGreater(len(used), 20)
        self.assertEqual(sorted(used - have), [])

    @unittest.skipUnless((build.VIEW / "sv.json").exists(), "the website is not here")
    def test_every_text_of_the_website_is_there(self):
        have = json.loads((build.VIEW / "sv.json").read_text(encoding="utf-8"))
        for f in ("app.js", "wiki.js", "flag.js"):
            used = set(re.findall(r"\bT\('([^']+)'", (build.VIEW / f).read_text(encoding="utf-8")))
            self.assertEqual(sorted(used - set(have)), [], f)
        for en, sv in have.items():
            self.assertEqual(sorted(re.findall(r"{\w+}", en)), sorted(re.findall(r"{\w+}", sv)), en)

    def test_the_maps_page(self):
        text = '<html lang="en"><style>a{}</style><a href="sv/" hreflang="sv" lang="sv" aria-label="Svenska">SV</a><b>Year</b><script src="app.js"></script>'
        out = build.in_swedish(text, {"Year": "År"})
        for part in ('lang="sv" data-up="../"', "<b>År</b>", 'href="../" hreflang="en"', '<script src="../sv.js"></script><script src="../app.js">'):
            self.assertIn(part, out)


class Dates(unittest.TestCase):
    def test_an_unchanged_source_keeps_its_date_for_a_month(self):
        p = page()
        row = lambda v: {"Resource": "Iron", "Value": v, "Unit": "t", "World share": "", "Year": "2025", "Ref": "[^x]"}
        ref = lambda day: Ref("x", "X", "https://example.org/", "", day, "feed:x")
        for day, value, shown in (("2026-01-01", "1", "2026-01-01"), ("2026-01-20", "1", "2026-01-01"), ("2026-01-31", "1", "2026-01-31"), ("2026-02-02", "2", "2026-02-02")):
            merge.merge(p, "Resources", "x", [row(value)], [ref(day)])
            self.assertEqual(p.refs["x"].checked, shown)


if __name__ == "__main__":
    unittest.main()
