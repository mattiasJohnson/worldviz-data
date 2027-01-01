"""Who the leaders are: born, died, and a photo that may be used.

Every leader has a page on the wiki, made by `build` from what the country pages already say and from three files here:

    people/facts.csv    one line for each person, from Wikidata (CC0)
    people/photos.csv   one line for each photo, with its photographer and licence, from Wikimedia Commons
    people/ids.csv      which person a name means, where the name alone does not settle it

Nothing on those pages is written text. To correct a line, change it and put `agent` or `human` under `by`:
it is then left alone. A line in photos.csv without a `file` means that this person gets no photo.

Anyone can edit Wikidata and Commons, so this is not one of the nightly feeds: somebody looks at the changes first.
"""
from __future__ import annotations

import csv
import html
import json
import re
import time
import urllib.parse
from pathlib import Path

from .feeds.wikidata import KNOWN, ODD, day, name
from .model import DELEGATES, ROOT, Page
from .net import get, get_json

HOME = ROOT / "people"
FACTS = ["id", "born", "born in", "died", "retrieved", "by"]
PHOTOS = ["id", "picture", "file", "author", "licence", "licence url", "retrieved", "by"]
IDS = ["page", "name", "id"]
OFFICES = ("Head of state", "Head of government", "Real power")
WIDTH = 250  # one of the widths that Commons keeps ready
LARGEST = 200_000  # bytes
# What may be shown by anyone for any purpose, as long as the photographer and the licence are named.
FREE = re.compile(r"^(Public domain|PD\b.*|No restrictions|CC0( 1\.0)?|CC BY(-SA)? \d\.\d( [a-z-]+)?|KOGL Type 1|GODL-India|OGL v?\d.*|Attribution)$", re.I)
ASK = """SELECT ?w ?img ?b ?bp ?d ?dp ?pn ?in WHERE {
  VALUES ?w { %s }
  OPTIONAL { ?w wdt:P18 ?img }
  OPTIONAL { ?w p:P569 [a wikibase:BestRank; psv:P569 [wikibase:timeValue ?b; wikibase:timePrecision ?bp]] }
  OPTIONAL { ?w p:P570 [a wikibase:BestRank; psv:P570 [wikibase:timeValue ?d; wikibase:timePrecision ?dp]] }
  OPTIONAL { ?w wdt:P19 ?p. ?p rdfs:label ?pn FILTER(lang(?pn) = "en") OPTIONAL { ?p wdt:P131 ?q. ?q rdfs:label ?in FILTER(lang(?in) = "en") } }
}"""
BUILDING = re.compile(r"hospital|clinic|infirmary|maternity|medical cent|palace|house|castle|manor|residence", re.I)


def read(file: str, home: Path | None = None) -> list[dict]:
    path = (home or HOME) / file
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def write(file: str, columns: list[str], rows: list[dict]) -> None:
    HOME.mkdir(exist_ok=True)
    with (HOME / file).open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, columns, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: int(r["id"][1:])))


def identify(pages: list[Page], known: dict | None = None) -> dict[tuple[str, str], str]:
    """{(page, a leader's name on that page): Wikidata's number}. Two people with one name: better none than the wrong one."""
    if known is None:
        known = json.loads(KNOWN.read_text(encoding="utf-8")) if KNOWN.exists() else {}
    who: dict[tuple[str, str], str] = {}
    for page in pages:
        called: dict[str, set] = {}
        for q, (title, label) in known.items():
            if n := name({"title": title, "label": label}, page.name):
                called.setdefault(n, set()).add(q)
        for r in (r for s in OFFICES for r in page.tables.get(s, []) if r["Name"] not in DELEGATES):
            if len(called.get(r["Name"], ())) == 1:
                who[page.slug, r["Name"]] = next(iter(called[r["Name"]]))
    return who


def everyone(pages: list[Page]) -> dict[tuple[str, str], str]:
    pages = [p for p in pages if p.kind in ("country", "territory", "region")]
    return identify(pages) | {(r["page"], r["name"]): r["id"] for r in read("ids.csv")}


def one(found: set[str]) -> str:
    """Where Wikidata gives several answers, none of them is used."""
    return next(iter(found)) if len(found) == 1 else ""


def ask(ids: list[str]) -> dict[str, dict]:
    """{person: {born, born in, died, file}}"""
    out: dict[str, dict] = {}
    for i in range(0, len(ids), 400):
        v: dict[str, dict[str, set]] = {}
        for b in get_json("https://query.wikidata.org/sparql", form={"format": "json", "query": ASK % " ".join("wd:" + q for q in ids[i:i + 400])})["results"]["bindings"]:
            b = {k: x["value"] for k, x in b.items()}
            p = v.setdefault(b["w"].rsplit("/", 1)[1], {"born": set(), "died": set(), "place": set(), "file": set()})
            p["born"].add(day(b.get("b"), b.get("bp")))
            p["died"].add(day(b.get("d"), b.get("dp")))
            p["place"].add(b.get("in", "") if BUILDING.search(b.get("pn", "")) else b.get("pn", ""))
            if b.get("img"):
                p["file"].add(urllib.parse.unquote(b["img"].rsplit("/", 1)[1]))
        for q, p in v.items():
            place = one(p["place"])
            files = sorted(p["file"], key=lambda f: (not f.lower().endswith((".jpg", ".jpeg")), f))
            out[q] = {"born": one(p["born"]), "born in": "" if ODD.search(place) else place, "died": one(p["died"]), "file": files[0] if files else ""}
    return out


def words(text: str) -> str:
    """Commons writes the photographer as HTML."""
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<(style|script)\b.*?</\1>|<[^>]+>", " ", text, flags=re.S))).strip(" .,")


def person(text: str) -> str:
    """Who to credit, without what Commons adds around the name, and without anybody's address."""
    text = re.sub(r"\b(?:mailto:)?[\w.+-]+@[\w-]+\.[\w.]+", "", text)
    text = re.sub(r"(?:File:)?[^:]{3,140}\.(?:jpe?g|png|tiff?|gif) ?: (?=\S)", "", text, flags=re.I)
    text = re.sub(r"\( ?(?:talk)? ?\)", "", text)
    text = re.sub(r"(\bunknown(?: author)?)(?: unknown(?: author)?)+\b(?: or not provided)?", r"\1", text, flags=re.I)
    return re.sub(r"\s+", " ", text.replace(" derivative work:", "; changed by")).strip(" .,;")


def licences(files: list[str]) -> dict[str, dict]:
    """{file: {author, licence, licence url, small}} for the files on Commons, whatever their licence."""
    out = {}
    for i in range(0, len(files), 50):
        url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "format": "json", "formatversion": 2, "prop": "imageinfo", "iiprop": "url|extmetadata", "iiurlwidth": WIDTH,
            "iiextmetadatafilter": "Artist|Attribution|LicenseShortName|LicenseUrl", "titles": "|".join("File:" + f for f in files[i:i + 50])})
        answer = get_json(url, tries=12)["query"]
        was = {n["to"]: n["from"] for n in answer.get("normalized", [])}
        for p in answer["pages"]:
            if not p.get("imageinfo"):
                continue
            info = p["imageinfo"][0]
            m = {k: words(str(x["value"])) for k, x in (info.get("extmetadata") or {}).items()}  # Commons sends [] when there is nothing
            out[was.get(p["title"], p["title"]).removeprefix("File:")] = {
                "author": person(m.get("Attribution") or m.get("Artist", "")), "licence": m.get("LicenseShortName", ""), "licence url": m.get("LicenseUrl", ""), "small": info.get("thumburl", "").split("?")[0].replace("//thumb.", "//upload.")}
    return out


def usable(x: dict) -> bool:
    """Free, and with somebody to credit where the licence asks for it."""
    return bool(FREE.match(x["licence"])) and bool(x["author"] or re.match(r"public|pd|cc0|no res", x["licence"], re.I))


def update(pages: list[Page], today: str, most: int = 10**6) -> list[str]:
    """Writes the files again, with at most this many new photos, and returns what somebody should look at."""
    notes = []
    ids = sorted(set(everyone(pages).values()), key=lambda q: int(q[1:]))
    found = ask(ids)
    facts, photos = ({r["id"]: r for r in read(f)} for f in ("facts.csv", "photos.csv"))
    feed = lambda r: not r or r["by"].startswith("feed:")
    for q in ids:
        new = {k: found.get(q, {}).get(k, "") for k in ("born", "born in", "died")}
        old = facts.get(q)
        if not feed(old) or old and all(old[k] == new[k] for k in new):
            continue
        if old:
            notes.append(f"{q}: " + ", ".join(f"{k} {old[k] or 'nothing'} becomes {new[k] or 'nothing'}" for k in new if old[k] != new[k]))
        facts[q] = {"id": q, **new, "retrieved": today, "by": "feed:wikidata"}
    write("facts.csv", FACTS, [r for q, r in facts.items() if q in set(ids)])
    photos = {q: r for q, r in photos.items() if q in set(ids)}
    # who leads today comes first, and the list is saved on the way, so that a run that is cut short can go on later
    who, now = everyone(pages), set()
    for p in pages:
        now |= {who.get((p.slug, r["Name"])) for s in OFFICES for r in p.tables.get(s, []) if not r["To"]}
    fresh = [(q, f) for q in sorted(ids, key=lambda q: q not in now) if (f := found.get(q, {}).get("file")) and feed(photos.get(q))
             and (photos.get(q, {}).get("file") != f or not (HOME / "photos" / photos[q]["picture"]).is_file())][:most]
    for i in range(0, len(fresh), 50):
        try:
            notes += fetch(fresh[i:i + 50], photos, today)
            print(f"{min(i + 50, len(fresh))} of {len(fresh)} photos tried", flush=True)
        finally:
            write("photos.csv", PHOTOS, list(photos.values()))
    return notes


def fetch(wanted: list[tuple[str, str]], photos: dict[str, dict], today: str) -> list[str]:
    """Saves the photos that may be used and adds them to `photos`."""
    notes, folder, refused = [], HOME / "photos", 0
    folder.mkdir(parents=True, exist_ok=True)
    about = licences(sorted({f for _, f in wanted}))
    for q, f in wanted:
        x = about.get(f)
        if not x or not x["small"] or not usable(x):
            notes.append(f"{q}: {f} is not used, licence: {(x or {}).get('licence') or 'unknown'}")
            continue
        time.sleep(0.5)  # one at a time, and no faster than Wikimedia asks
        try:
            picture = get(x["small"], "image/*", tries=8)
        except OSError as e:
            notes.append(f"{q}: {f} did not download ({e})")
            refused += 1
            if refused == 10:  # Wikimedia does not want us now, so leave it alone
                raise OSError("ten photos in a row did not download") from e
            continue
        refused = 0
        kind = next((k for start, k in ((b"\xff\xd8\xff", "jpg"), (b"\x89PNG", "png")) if picture.startswith(start)), "")
        if not kind or len(picture) > LARGEST:
            notes.append(f"{q}: {f} is not used: {'too large' if kind else 'neither JPEG nor PNG'}")
            continue
        if q in photos:
            notes.append(f"{q}: a new photo, {f}")
            (folder / photos[q]["picture"]).unlink(missing_ok=True)
        (folder / f"{q}.{kind}").write_bytes(picture)
        photos[q] = {"id": q, "picture": f"{q}.{kind}", "file": f, **{k: x[k] for k in ("author", "licence", "licence url")}, "retrieved": today, "by": "feed:commons"}
    return notes


def check(pages: list[Page], home: Path | None = None) -> tuple[list[str], list[str]]:
    """What is wrong in the three files, and what looks wrong. A nightly update can cause the second kind, so that must not stop it."""
    from .check import real_date
    home, bad, odd = home or HOME, [], []
    slugs, who = {p.slug: p for p in pages}, everyone(pages)
    for r in read("ids.csv", home):
        if r["page"] not in slugs or not any(x["Name"] == r["name"] for s in OFFICES for x in slugs[r["page"]].tables.get(s, [])):
            odd.append(f"people/ids.csv: {r['page']} has no leader called {r['name']}")
    facts = {}
    for r in read("facts.csv", home):
        if not re.fullmatch(r"Q\d+", r["id"]) or r["id"] in facts:
            bad.append(f"people/facts.csv: {r['id']} is not a number of Wikidata, or is there twice")
        bad += [f"people/facts.csv: {r['id']} has no good date under '{k}'" for k in ("born", "died", "retrieved") if (r[k] or k == "retrieved") and not real_date(r[k])]
        facts[r["id"]] = r
    for (slug, name), q in who.items():   # dates that cannot be right mean that the wrong person was found
        f = facts.get(q, {})
        for s in OFFICES:
            for r in slugs[slug].tables.get(s, []):
                if r["Name"] == name and (f.get("born") and r["From"][:4] < f["born"][:4] or f.get("died") and max(r["From"], r["To"])[:4] > f["died"][:4]):
                    odd.append(f"{slug}: {name} held office from {r['From']} to {r['To'] or 'now'}, but people/facts.csv has {q} living from {f['born'] or '?'} to {f['died'] or 'now'}")
    kept, listed = {p.name for p in (home / "photos").glob("*.*")}, set()
    for r in read("photos.csv", home):
        if not r["file"]:
            continue
        listed.add(r["picture"])
        if r["picture"] not in kept:
            bad.append(f"people/photos.csv: {r['picture']} is not in people/photos")
        if len(r["author"]) > 200 or re.search(r"\w@[\w-]+\.\w", r["author"]):
            bad.append(f"people/photos.csv: {r['id']} should have only a name under 'author'")
        if not usable(r):
            bad.append(f"people/photos.csv: {r['id']} has no licence that allows it here, or nobody to credit")
    return bad + [f"people/photos/{f} is not in people/photos.csv" for f in sorted(kept - listed)], odd
