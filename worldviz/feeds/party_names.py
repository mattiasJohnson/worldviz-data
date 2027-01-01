"""What each party is called in its own language, from Wikidata (CC0).

`parties/ids.csv` says which Wikidata entry a party on a page is. This feed adds a line for each new party: with an id when one
entry clearly fits, and without one when none does. To correct a line, change it and put `agent` or `human` under `by`:
it is then left alone. Delete the party's row on the page as well, and run the feed again.
A line without an id means that the party gets no name from here. That is right for a party under a name it has since
given up, because Wikidata tells what it is called now. `language` is only for a party whose language is not its country's.

The name is the title of the article in that language's Wikipedia, because titles are watched more closely than Wikidata's own text.
A name that is the same as the one already on the page is left out, and so are parties whose language is unclear.
A name stays as it was when Wikipedia moves the article, since most moves mean that the party has a new name. It is reported instead.
"""
from __future__ import annotations

import csv
import json
import re
import unicodedata
import urllib.parse
from datetime import date
from pathlib import Path

from ..merge import STILL_FRESH, merge
from ..model import ROOT, Page, Ref
from ..net import get_json
from ..people import everyone
from .parties import LIST, party_name
from .wikidata import KNOWN

IDS = ROOT / "parties" / "ids.csv"
COLUMNS = ["page", "party", "id", "language", "by"]
KEPT = ROOT / "cache" / "wikidata-party-names.json"
SPARQL = "https://query.wikidata.org/sparql"

# The language that parties in a country are named in. "sv?" counts only for a party that Wikidata itself says has a name in
# Swedish, such as one of a minority. "+" joins languages that parties use side by side. Left out: countries whose parties have English names.
LANGUAGES = {
    "afghanistan": "fa ps?", "albania": "sq", "algeria": "ar", "andorra": "ca", "angola": "pt", "argentina": "es", "armenia": "hy", "austria": "de", "azerbaijan": "az",
    "bahrain": "ar", "bangladesh": "bn", "belarus": "be", "belgium": "nl? fr? de?", "benin": "fr", "bhutan": "dz", "bolivia": "es", "bosnia-and-herzegovina": "bs sr? hr?",
    "brazil": "pt", "bulgaria": "bg", "burkina-faso": "fr", "burundi": "fr", "cambodia": "km", "cameroon": "fr", "canada": "fr?", "cape-verde": "pt",
    "central-african-republic": "fr", "chad": "fr", "chile": "es", "china": "zh-hans", "colombia": "es", "comoros": "fr", "costa-rica": "es", "croatia": "hr", "cuba": "es",
    "cyprus": "el tr?", "czechia": "cs", "czechoslovakia": "cs sk?", "denmark": "da", "djibouti": "fr", "dominican-republic": "es", "dr-congo": "fr", "east-germany": "de",
    "ecuador": "es", "egypt": "ar", "el-salvador": "es", "equatorial-guinea": "es", "eritrea": "ti", "estonia": "et", "ethiopia": "am", "finland": "fi sv?", "france": "fr",
    "gabon": "fr", "georgia": "ka", "germany": "de", "germany-before-1945": "de", "greece": "el", "guatemala": "es", "guinea": "fr", "guinea-bissau": "pt", "haiti": "fr ht?",
    "honduras": "es", "hungary": "hu", "iceland": "is", "india": "hi? bn? ta? te? mr? ml? kn? pa? gu? or? as? ur?", "indonesia": "id", "iran": "fa", "iraq": "ar ckb? ku?",
    "ireland": "ga?", "israel": "he ar?", "italy": "it de?", "ivory-coast": "fr", "japan": "ja", "jordan": "ar", "kazakhstan": "kk", "kingdom-of-serbia": "sr",
    "kosovo": "sq sr?", "kuwait": "ar", "kyrgyzstan": "ky", "laos": "lo", "latvia": "lv", "lebanon": "ar", "libya": "ar", "liechtenstein": "de", "lithuania": "lt",
    "luxembourg": "lb", "madagascar": "fr mg?", "malaysia": "ms", "maldives": "dv", "mali": "fr", "malta": "mt", "mauritania": "ar", "mexico": "es", "moldova": "ro",
    "monaco": "fr", "mongolia": "mn", "montenegro": "sr", "morocco": "ar", "mozambique": "pt", "myanmar": "my", "nepal": "ne", "netherlands": "nl", "nicaragua": "es",
    "niger": "fr", "north-korea": "ko", "north-macedonia": "mk sq?", "norway": "nb", "pakistan": "ur", "palestine": "ar", "panama": "es", "paraguay": "es", "peru": "es",
    "poland": "pl", "portugal": "pt", "republic-of-the-congo": "fr", "romania": "ro hu?", "russia": "ru", "russian-empire": "ru", "san-marino": "it",
    "sao-tome-and-principe": "pt", "senegal": "fr", "serbia": "sr", "slovakia": "sk hu?", "slovenia": "sl", "somalia": "so", "south-africa": "af? zu? xh?", "south-korea": "ko",
    "soviet-russia": "ru", "soviet-union": "ru", "spain": "es ca? eu? gl?", "sri-lanka": "si ta?", "sudan": "ar", "suriname": "nl", "sweden": "sv", "switzerland": "de+fr",
    "syria": "ar", "taiwan": "zh-hant", "tajikistan": "tg", "tanzania": "sw?", "thailand": "th", "timor-leste": "pt", "togo": "fr", "tunisia": "ar", "turkiye": "tr",
    "turkmenistan": "tk", "ukraine": "uk", "united-kingdom": "cy? ga?", "uruguay": "es", "uzbekistan": "uz", "venezuela": "es", "vietnam": "vi", "yemen": "ar", "yugoslavia": "sh",
}
CALLED = {
    "af": "Afrikaans", "am": "Amharic", "ar": "Arabic", "as": "Assamese", "az": "Azerbaijani", "be": "Belarusian", "bg": "Bulgarian", "bn": "Bengali", "bs": "Bosnian", "ca": "Catalan",
    "ckb": "Central Kurdish", "cs": "Czech", "cy": "Welsh", "da": "Danish", "de": "German", "dv": "Dhivehi", "dz": "Dzongkha", "el": "Greek", "es": "Spanish", "et": "Estonian",
    "eu": "Basque", "fa": "Persian", "fi": "Finnish", "fr": "French", "ga": "Irish", "gl": "Galician", "gu": "Gujarati", "he": "Hebrew", "hi": "Hindi", "hr": "Croatian",
    "ht": "Haitian Creole", "hu": "Hungarian", "hy": "Armenian", "id": "Indonesian", "is": "Icelandic", "it": "Italian", "ja": "Japanese", "ka": "Georgian", "kk": "Kazakh",
    "km": "Khmer", "kn": "Kannada", "ko": "Korean", "ku": "Kurdish", "ky": "Kyrgyz", "lb": "Luxembourgish", "lo": "Lao", "lt": "Lithuanian", "lv": "Latvian", "mg": "Malagasy",
    "mk": "Macedonian", "ml": "Malayalam", "mn": "Mongolian", "mr": "Marathi", "ms": "Malay", "mt": "Maltese", "my": "Burmese", "nb": "Norwegian", "ne": "Nepali", "nl": "Dutch",
    "or": "Odia", "pa": "Punjabi", "pl": "Polish", "ps": "Pashto", "pt": "Portuguese", "ro": "Romanian", "ru": "Russian", "sh": "Serbo-Croatian", "si": "Sinhala", "sk": "Slovak",
    "sl": "Slovenian", "so": "Somali", "sq": "Albanian", "sr": "Serbian", "sv": "Swedish", "sw": "Swahili", "ta": "Tamil", "te": "Telugu", "tg": "Tajik", "th": "Thai",
    "ti": "Tigrinya", "tk": "Turkmen", "tr": "Turkish", "uk": "Ukrainian", "ur": "Urdu", "uz": "Uzbek", "vi": "Vietnamese", "xh": "Xhosa", "zh-hans": "Chinese", "zh-hant": "Chinese",
    "zu": "Zulu",
    # only for names of places
    "ay": "Aymara", "bi": "Bislama", "ch": "Chamorro", "cnr": "Montenegrin", "crs": "Seychellois Creole", "fj": "Fijian", "fo": "Faroese", "gil": "Gilbertese", "gn": "Guarani",
    "gv": "Manx", "hif": "Fiji Hindi", "ho": "Hiri Motu", "kl": "Greenlandic", "la": "Latin", "mh": "Marshallese", "mi": "Māori", "na": "Nauruan", "nd": "Northern Ndebele",
    "niu": "Niuean", "nn": "Norwegian Nynorsk", "nr": "Southern Ndebele", "nso": "Northern Sotho", "ny": "Chewa", "ota": "Ottoman Turkish", "pap": "Papiamento", "pau": "Palauan",
    "qu": "Quechua", "rar": "Cook Islands Māori", "rm": "Romansh", "rn": "Kirundi", "rw": "Kinyarwanda", "sg": "Sango", "sm": "Samoan", "sn": "Shona", "ss": "Swazi", "st": "Sotho",
    "tet": "Tetum", "tkl": "Tokelauan", "tl": "Filipino", "tn": "Tswana", "to": "Tongan", "tpi": "Tok Pisin", "ts": "Tsonga", "tvl": "Tuvaluan", "ve": "Venda", "zgh": "Tamazight",
}
LATIN = set("af az bs ca cs cy da de es et eu fi fr ga gl hr ht hu id is it lb lt lv mg ms mt nb nl pl pt ro sh sk sl so sq sv sw tk tr uz vi xh zu "
            "ay bi ch cnr crs fj fo gil gn gv hif ho kl la mh mi na nd niu nn nr nso ny pap pau qu rar rm rn rw sg sm sn ss st tet tkl tl tn to tpi ts tvl ve".split())
# Wikidata writes some languages under several codes. The first that has a name counts.
SPELLED = {"nb": ("nb", "no"), "zh-hans": ("zh-hans", "zh-cn", "zh"), "zh-hant": ("zh-hant", "zh-tw", "zh"), "fa": ("fa", "prs", "fa-af"), "ku": ("ku", "ku-latn"), "tl": ("tl", "fil")}
SKIP = re.compile(r"(independent|not listed|other|vacant|non-|no party|appointed|nominated|ex.officio|members? |seats? |representatives? |not in any)", re.I)
SMALL = set("the of for and in a an to de du des la le les party s".split())

LABELS = """SELECT ?p ?k ?v WHERE {
  { VALUES ?p { %(ids)s } ?p rdfs:label ?v BIND("label" AS ?k) } UNION { VALUES ?p { %(ids)s } ?p wdt:P1705|wdt:P1448 ?v BIND("native" AS ?k) }
  UNION { VALUES ?p { %(ids)s } ?w schema:about ?p; schema:name ?v; schema:isPartOf/wikibase:wikiGroup "wikipedia" BIND("title" AS ?k) }%(more)s
}"""
KINDS = "SELECT ?t WHERE { VALUES ?top { wd:Q7278 wd:Q388602 wd:Q6138528 } ?t wdt:P279* ?top }"  # parties, coalitions and lists of candidates
MEMBERS = "SELECT ?p ?c WHERE { VALUES ?t { %s } ?p wdt:P31 ?t; wdt:P17 ?c }"  # of the whole world: to ask for one country takes Wikidata far longer
CANDIDATES = """SELECT ?p ?v WHERE { VALUES ?p { %s } ?p rdfs:label|wdt:P1705|wdt:P1448 ?v FILTER(lang(?v) IN ("en", "mul", %s)) }"""


# ---- which entry a party is

def plain(s: str) -> str:
    s = "".join(c for c in unicodedata.normalize("NFKD", s.replace("’", "").replace("'", "")) if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", " ", s.lower()).strip()


def core(name: str, country: str) -> str:
    """The words that tell one party of a country from another: "Liberal Party of Canada" and "Liberal Party" are the same there."""
    own = [w[:4] for w in plain(country).split() if len(w) > 3]
    return " ".join(sorted(w for w in plain(name).split() if w not in SMALL and w[:4] not in own))


def bare(name: str) -> str:
    return re.sub(r"\s*\([^()]*\)", "", name).strip()


def choose(party: str, country: str, found: dict[str, set[str]]) -> str:
    """The one entry whose name is this party's. None, or more than one: better no name than a wrong one."""
    want = plain(bare(party))
    for fits in (lambda n: plain(n) == want, lambda n: core(n, country) == core(bare(party), country) != ""):
        hits = [q for q, names in found.items() if any(fits(bare(n)) for n in names)]
        if hits:
            return hits[0] if len(hits) == 1 else ""
    return ""


def last(url: str) -> str:
    return url.rsplit("/", 1)[1]


def codes(langs: str) -> list[str]:
    """Every code under which Wikidata may have a name, for a line in LANGUAGES."""
    return list(dict.fromkeys(s for c in re.findall(r"[a-z-]+", langs) for s in SPELLED.get(c, (c,))))


def ask(query: str) -> list[dict]:
    return [{k: (x["value"], x.get("xml:lang", "")) for k, x in b.items()} for b in get_json(SPARQL, form={"format": "json", "query": query})["results"]["bindings"]]


def everywhere() -> dict[str, list[str]]:
    """{country: its parties}"""
    out: dict[str, list[str]] = {}
    kinds = sorted({last(b["t"][0]) for b in ask(KINDS)} - {"Q7278"})
    for some in (["Q7278"], kinds):
        for b in ask(MEMBERS % " ".join("wd:" + k for k in some)):
            out.setdefault(last(b["c"][0]), []).append(last(b["p"][0]))
    return out


def candidates(country: Page, parties: list[str]) -> dict[str, set[str]]:
    """{entry: what it is called}"""
    out: dict[str, set[str]] = {}
    langs = ", ".join(f'"{s}"' for s in codes(LANGUAGES[country.slug]))
    parties = sorted(set(parties))
    for i in range(0, len(parties), 500):
        for b in ask(CANDIDATES % (" ".join("wd:" + q for q in parties[i:i + 500]), langs)):
            out.setdefault(last(b["p"][0]), set()).add(b["v"][0])
    return out


def read() -> dict[tuple[str, str], dict]:
    if not IDS.exists():
        return {}
    with IDS.open(encoding="utf-8", newline="") as f:
        return {(r["page"], r["party"]): r for r in csv.DictReader(f)}


def write(ids: dict[tuple[str, str], dict]) -> None:
    IDS.parent.mkdir(exist_ok=True)
    with IDS.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, COLUMNS, lineterminator="\n")
        w.writeheader()
        w.writerows(ids[k] for k in sorted(ids))


def parties_on(page: Page) -> list[str]:
    found = dict.fromkeys(r["Party"] for s in ("Parliament", "Leaders' parties", "Party positions") for r in page.tables.get(s, []))
    return [p for p in found if not SKIP.match(p)]


def leaders_ids(pages: list[Page]) -> dict[tuple[str, str], str]:
    """{(page, a party there as the feed of leaders' parties writes it): its entry}. A name that two entries share on one page is left out."""
    known = json.loads(KNOWN.read_text(encoding="utf-8")) if KNOWN.exists() else {}
    listed = json.loads(LIST.read_text(encoding="utf-8"))["parties"] if LIST.exists() else {}
    who = everyone(pages)
    out: dict[tuple[str, str], set] = {}
    for p in pages:
        for r in p.tables.get("Leaders' parties", []):
            for m in listed.get(who.get((p.slug, r["Name"]), ""), []):
                if r["By"] == "feed:parties" and m["party"] in known and party_name(dict(zip(("title", "label"), known[m["party"]]))) == r["Party"]:
                    out.setdefault((p.slug, r["Party"]), set()).add(m["party"])
    return {k: next(iter(qs)) for k, qs in out.items() if len(qs) == 1}


# ---- what it is called

def fits(name: str, lang: str) -> bool:
    """Whether the name is written in that language's letters. A label in the wrong language often is not."""
    letters = [c for c in name if unicodedata.category(c) in ("Lu", "Ll", "Lt", "Lo")]
    latin = sum("LATIN" in unicodedata.name(c, "") for c in letters)
    return bool(letters) and (latin == len(letters) if lang in LATIN else latin * 2 < len(letters)) and not re.search(r"[<>{}|\[\]]|https?:", name) and len(name) <= 150


def tidy(name: str) -> str:
    """Without the marks around a whole name, and without the strokes that only stretch Arabic letters.
    Wikidata drops the invisible joiner that Sinhala needs to write "Sri" as one sign, so it is put back."""
    name = re.sub("\u0dca(?=[\u0dba\u0dbb])", "\u0dca\u200d", name.replace("\u0640", "").strip())
    return name[1:-1] if name[:1] + name[-1:] in ('""', "“”", "„“", "„”", "«»") and not re.search(r'["“”„«»]', name[1:-1]) else name


def called(entry: dict, langs: str, first: str = "title") -> list[tuple[str, str]]:
    """[(language, name)] for a party or a place, where `langs` is its country's line in LANGUAGES. `first` is the kind of name to try first."""
    def own(lang: str) -> str:
        for kind in dict.fromkeys((first, "title", "native", "label")):
            if lang.startswith("zh") and kind == "title":
                continue  # the Chinese Wikipedia mixes both ways of writing
            for code in SPELLED.get(lang, (lang,)):
                n = entry.get(kind, {}).get(code, "")
                # "(Marxist)" belongs to a name in South Asia, and then the English label has it too. Elsewhere "(Sweden)" only keeps two articles apart.
                n = tidy(n if lang in ("hi", "ne", "ur", "bn") and "(" in entry.get("label", {}).get("en", "") else bare(n))
                if n and fits(n, lang):
                    if lang in ("zu", "xh", "nr", "ss") and re.match("[AEIOU][A-Z][a-z]", n[0].upper() + n[1:]):
                        return n[0].lower() + n[1:]  # iNingizimu Afrika: the prefix stays small
                    return n[0].upper() + n[1:] if lang in LATIN else n
        return ""
    if "+" in langs:
        want = langs.split("+")
    else:
        said = [x for x in (w.rstrip("?") for w in langs.split()) if any(c in entry.get("native", {}) for c in SPELLED.get(x, (x,)))]
        usual = [w for w in langs.split() if not w.endswith("?")]
        want = usual if not said or set(usual) & set(said) else said[:1]
    return [(x, n) for x in want if (n := own(x))]


def names(wanted: dict[str, set[str]], today: str, file: Path | None = None, more: str = "") -> tuple[dict[str, dict], str]:
    """{entry: {title, native and label, each by language}}, and the day that was asked. `wanted` has the languages for each entry.
    Asked again when a month old, or for a new party."""
    file = file or KEPT
    kept = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {"asked": "", "names": {}}
    have = kept["names"]
    wanted = {q: langs | {"en"} for q, langs in wanted.items()}
    old = not kept["asked"] or (date.fromisoformat(today) - date.fromisoformat(kept["asked"])).days >= STILL_FRESH
    if old:
        wanted = {q: set(e["in"].split()) for q, e in have.items()} | wanted
    need = sorted(q for q, langs in wanted.items() if old or q not in have or not langs <= set(have[q]["in"].split()))
    if not need:
        return have, kept["asked"]
    found: dict[str, dict] = {q: {"in": " ".join(sorted(wanted[q]))} for q in need}
    for i in range(0, len(need), 250):
        for b in ask(LABELS % {"more": more, "ids": " ".join("wd:" + q for q in need[i:i + 250])}):
            (name, lang), q = b["v"], last(b["p"][0])
            if lang in wanted[q]:
                e = found[q].setdefault(b["k"][0], {})
                e[lang] = min(name, e.get(lang, name))  # of two, always the same one
    everything = {q: {k: dict(sorted(x.items())) if k != "in" else x for k, x in sorted(e.items())} for q, e in sorted((have | found).items())}
    on = today if old else kept["asked"]
    file.write_text(json.dumps({"asked": on, "names": everything}, ensure_ascii=False, separators=(",", ":")).replace('},"Q', '},\n"Q') + "\n", encoding="utf-8")
    return everything, on


def rows_for(page: Page, langs: str, ids: dict, entries: dict) -> list[dict]:
    out = []
    for party in parties_on(page):
        q = ids.get((page.slug, party), {}).get("id")
        for lang, name in called(entries.get(q, {}), ids[page.slug, party]["language"] or langs) if q else ():
            if f" {plain(name)} " not in f" {plain(party)} ":  # it already goes by that name here
                out.append({"Party": party, "Original name": name, "Language": CALLED[lang], "Ref": "[^wikidata-party-names]"})
    return out


def link(ids: list[str], langs: str) -> str:
    """Shows the reader the same names."""
    asked = ", ".join(f'"{s}"' for s in codes(langs))
    return "https://query.wikidata.org/#" + urllib.parse.quote(
        'SELECT ?party ?english ?name ?article WHERE { VALUES ?party { %s } OPTIONAL { ?party rdfs:label ?english FILTER(lang(?english) = "en") } '
        "OPTIONAL { ?party rdfs:label ?name FILTER(lang(?name) IN (%s)) } OPTIONAL { ?a schema:about ?party; schema:name ?article FILTER(lang(?article) IN (%s)) } }" % (" ".join("wd:" + q for q in ids), asked, asked), safe="")


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    ids, by_slug = read(), {p.slug: p for p in pages}
    home = lambda p: by_slug.get(p.meta.get("country", "")) if p.kind == "region" else p
    todo = [(p, h) for p in pages if (h := home(p)) and h.slug in LANGUAGES and parties_on(p)]
    leading, looked, all_parties = leaders_ids(pages), {}, None
    for page, country in todo:
        for party in parties_on(page):
            if (page.slug, party) in ids:
                continue
            q = leading.get((page.slug, party), "")
            if not q and country.meta.get("wikidata"):
                if country.slug not in looked:
                    all_parties = all_parties or everywhere()
                    looked[country.slug] = candidates(country, all_parties.get(country.meta["wikidata"], []))
                q = choose(party, country.name, looked[country.slug])
            ids[page.slug, party] = {"page": page.slug, "party": party, "id": q or "", "language": "", "by": "feed:party-names"}
            notes.append(f"{page.name}, Party names: {party} is new, " + (f"taken to be {q}" if q else "and no entry on Wikidata clearly fits, so it has no original name"))
    here = {(p.slug, n) for p, _ in todo for n in parties_on(p)}
    write({k: r for k, r in ids.items() if k in here or k[0] not in by_slug or not r["by"].startswith("feed:")})
    wanted: dict[str, set[str]] = {}
    for page, country in todo:
        for party in parties_on(page):
            if (r := ids[page.slug, party])["id"]:
                wanted.setdefault(r["id"], set()).update(codes(r["language"] or LANGUAGES[country.slug]))
    entries, on = names(wanted, today)
    for page, country in todo:
        langs = LANGUAGES[country.slug]
        rows = rows_for(page, langs, ids, entries)
        was = {(r["Party"], r["Language"]): r["Original name"] for r in page.tables.get("Party names", []) if r["By"] == "feed:party-names"}
        for r in rows:
            if (old := was.get((r["Party"], r["Language"]), r["Original name"])) != r["Original name"]:
                notes.append(f"{page.name}, Party names: kept [{old}] for {r['Party']}; Wikipedia now has [{r['Original name']}]")
                r["Original name"] = old
        used = list(dict.fromkeys(ids[page.slug, r["Party"]]["id"] for r in rows))
        notes += merge(page, "Party names", "party-names", rows, [Ref("wikidata-party-names", f"Wikidata: names of parties, {page.name}", link(used, " ".join([langs, *(ids[page.slug, r["Party"]]["language"] for r in rows)])), "", on, "feed:party-names")])
    return notes
