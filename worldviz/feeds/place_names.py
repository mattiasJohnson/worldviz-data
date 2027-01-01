"""What each country, territory and region is called in its own languages, from Wikidata (CC0).

LANGUAGES says which languages count: those that are official in the whole place, or that its government works in.
Places whose only such language is English are not in it. A name that is the same as the page's own is left out.
The name is the title of the article in that language's Wikipedia, as it is for parties: see `party_names`.
A name stays as it was when Wikipedia moves the article. That is reported instead.
"""
from __future__ import annotations

from ..merge import merge
from ..model import ROOT, Page, Ref
from .party_names import CALLED, called, codes, names

KEPT = ROOT / "cache" / "wikidata-place-names.json"
LANGUAGES = {
    "afghanistan": "ps fa", "albania": "sq", "algeria": "ar zgh", "andorra": "ca", "angola": "pt", "argentina": "es", "armenia": "hy", "austria": "de",
    "austria-hungary": "de hu", "azerbaijan": "az", "bahrain": "ar", "bangladesh": "bn", "belarus": "be ru", "belgium": "nl fr de", "benin": "fr", "bhutan": "dz",
    "bolivia": "es ay gn", "bosnia-and-herzegovina": "bs hr sr", "botswana": "tn", "brazil": "pt", "brunei": "ms", "bulgaria": "bg", "burkina-faso": "fr", "burundi": "rn fr",
    "cambodia": "km", "cameroon": "fr", "canada": "fr", "cape-verde": "pt", "central-african-republic": "fr sg", "chad": "fr ar", "chile": "es", "china": "zh-hans",
    "colombia": "es", "comoros": "ar fr", "costa-rica": "es", "croatia": "hr", "cuba": "es", "cyprus": "el tr", "czechia": "cs", "czechoslovakia": "cs sk", "denmark": "da",
    "djibouti": "fr ar", "dominican-republic": "es", "dr-congo": "fr", "east-germany": "de", "ecuador": "es", "egypt": "ar", "el-salvador": "es",
    "equatorial-guinea": "es fr pt", "eritrea": "ti ar", "estonia": "et", "ethiopia": "am", "fiji": "fj", "finland": "fi sv", "france": "fr", "gabon": "fr",
    "georgia": "ka", "germany": "de", "germany-before-1945": "de", "greece": "el", "guatemala": "es", "guinea": "fr", "guinea-bissau": "pt", "haiti": "ht fr", "honduras": "es",
    "hungary": "hu", "iceland": "is", "india": "hi", "indonesia": "id", "iran": "fa", "iraq": "ar ckb", "ireland": "ga", "israel": "he", "italy": "it", "ivory-coast": "fr",
    "japan": "ja", "jordan": "ar", "kazakhstan": "kk ru", "kenya": "sw", "kingdom-of-montenegro": "sr", "kingdom-of-serbia": "sr", "kiribati": "gil", "kosovo": "sq sr",
    "kuwait": "ar", "kyrgyzstan": "ky ru", "laos": "lo", "latvia": "lv", "lebanon": "ar", "lesotho": "st", "libya": "ar", "liechtenstein": "de", "lithuania": "lt",
    "luxembourg": "lb fr de", "madagascar": "mg fr", "malawi": "ny", "malaysia": "ms", "maldives": "dv", "malta": "mt", "marshall-islands": "mh", "mauritania": "ar",
    "mauritius": "fr", "mexico": "es", "moldova": "ro", "monaco": "fr", "mongolia": "mn", "montenegro": "cnr", "morocco": "ar zgh", "mozambique": "pt", "myanmar": "my",
    "nauru": "na", "nepal": "ne", "netherlands": "nl", "new-zealand": "mi", "nicaragua": "es", "north-korea": "ko", "north-macedonia": "mk sq", "norway": "nb nn", "oman": "ar",
    "ottoman-empire": "ota", "pakistan": "ur", "palau": "pau", "palestine": "ar", "panama": "es", "papua-new-guinea": "tpi", "paraguay": "es gn", "peru": "es",
    "philippines": "tl", "poland": "pl", "portugal": "pt", "qatar": "ar", "republic-of-the-congo": "fr", "romania": "ro", "russia": "ru", "russian-empire": "ru", "rwanda": "rw",
    "samoa": "sm", "san-marino": "it", "sao-tome-and-principe": "pt", "saudi-arabia": "ar", "senegal": "fr", "serbia": "sr", "singapore": "ms zh-hans ta",
    "slovakia": "sk", "slovenia": "sl", "somalia": "so ar", "south-africa": "af zu xh nso tn st ts ss ve nr", "south-korea": "ko", "soviet-russia": "ru", "soviet-union": "ru",
    "spain": "es", "sri-lanka": "si ta", "sudan": "ar", "suriname": "nl", "sweden": "sv", "switzerland": "de fr it rm", "syria": "ar", "taiwan": "zh-hant", "tajikistan": "tg",
    "tanzania": "sw", "thailand": "th", "timor-leste": "tet pt", "togo": "fr", "tonga": "to", "tunisia": "ar", "turkiye": "tr", "turkmenistan": "tk",
    "ukraine": "uk", "united-arab-emirates": "ar", "uruguay": "es", "uzbekistan": "uz", "vanuatu": "bi fr", "vatican-city": "it la", "venezuela": "es", "vietnam": "vi",
    "yemen": "ar", "yugoslavia": "sh sl mk",
    "american-samoa": "sm", "aruba": "nl pap", "caribbean-netherlands": "nl", "curacao": "pap nl", "faroe-islands": "fo da", "french-guiana": "fr",
    "french-polynesia": "fr", "greenland": "kl", "guadeloupe": "fr", "guam": "ch", "hong-kong": "zh-hant", "isle-of-man": "gv", "macau": "zh-hant pt", "martinique": "fr",
    "mayotte": "fr", "new-caledonia": "fr", "northern-mariana-islands": "ch", "puerto-rico": "es", "reunion": "fr", "saint-barthelemy": "fr", "saint-martin": "fr",
    "saint-pierre-and-miquelon": "fr", "sint-maarten": "nl", "wallis-and-futuna": "fr",
}
# The pages of countries name their entry themselves.
ENTRIES = {
    "american-samoa": "Q16641", "aruba": "Q21203", "caribbean-netherlands": "Q27561", "curacao": "Q25279", "faroe-islands": "Q4628", "french-guiana": "Q3769", "french-polynesia": "Q30971", "greenland": "Q223", "guadeloupe": "Q17012",
    "guam": "Q16635", "hong-kong": "Q8646", "isle-of-man": "Q9676", "macau": "Q14773", "martinique": "Q17054", "mayotte": "Q17063", "new-caledonia": "Q33788", "northern-mariana-islands": "Q16644", "puerto-rico": "Q1183",
    "reunion": "Q17070", "saint-barthelemy": "Q25362", "saint-martin": "Q126125", "saint-pierre-and-miquelon": "Q34617", "sint-maarten": "Q26273", "wallis-and-futuna": "Q35555",
    "baden-wuerttemberg": "Q985", "bavaria": "Q980", "berlin": "Q64", "brandenburg": "Q1208", "bremen": "Q1209", "hamburg": "Q1055", "hesse": "Q1199", "lower-saxony": "Q1197", "mecklenburg-vorpommern": "Q1196",
    "north-rhine-westphalia": "Q1198", "rhineland-palatinate": "Q1200", "saarland": "Q1201", "saxony": "Q1202", "saxony-anhalt": "Q1206", "schleswig-holstein": "Q1194", "thuringia": "Q1205",
}
# Where another kind of name on Wikidata fits better than the article's title, which is long, outdated or about one period only.
FIRST = {
    ("cambodia", "km"): "label", ("china", "zh-hans"): "short", ("cyprus", "tr"): "label", ("germany-before-1945", "de"): "native", ("hong-kong", "zh-hant"): "label",
    ("kosovo", "sr"): "label", ("macau", "zh-hant"): "label", ("north-macedonia", "mk"): "native", ("palestine", "ar"): "label", ("singapore", "zh-hans"): "label",
    ("south-africa", "zu"): "native",
}
SHORT = """
  UNION { VALUES ?p { wd:Q148 } ?p wdt:P1813 ?v BIND("short" AS ?k) }"""


def languages(page: Page) -> str:
    return LANGUAGES.get(page.slug) or LANGUAGES.get(page.meta.get("country", ""), "")


def rows_for(page: Page, entry: dict) -> list[dict]:
    found = [x for lang in languages(page).split() for x in called(entry, lang, FIRST.get((page.slug, lang), "title"))]
    return [{"Original name": name, "Language": CALLED[lang], "Ref": "[^wikidata-name]"} for lang, name in found if name.casefold() != page.name.casefold()]


def run(pages, today: str) -> list[str]:
    notes: list[str] = []
    todo = []
    for page in pages:
        if page.kind in ("country", "territory", "region") and languages(page):
            if q := page.meta.get("wikidata") or ENTRIES.get(page.slug):
                todo.append((page, q))
            else:
                notes.append(f"{page.name}, Names: add its entry on Wikidata to ENTRIES in place_names.py")
    wanted: dict[str, set[str]] = {}
    for page, q in todo:
        wanted.setdefault(q, set()).update(codes(languages(page)))
    entries, on = names(wanted, today, KEPT, SHORT)
    for page, q in todo:
        rows = rows_for(page, entries.get(q, {}))
        was = {r["Language"]: r["Original name"] for r in page.tables.get("Names", []) if r["By"] == "feed:place-names"}
        for r in rows:
            if (old := was.get(r["Language"], r["Original name"])) != r["Original name"]:
                notes.append(f"{page.name}, Names: kept [{old}]; Wikidata now has [{r['Original name']}]")
                r["Original name"] = old
        notes += merge(page, "Names", "place-names", rows, [Ref("wikidata-name", f"Wikidata: {page.name}", f"https://www.wikidata.org/wiki/{q}", "", on, "feed:place-names")])
    return notes
