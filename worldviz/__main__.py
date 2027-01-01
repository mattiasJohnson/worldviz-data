"""Commands: python3 -m worldviz <check|update|verify|review|due|nightly|build|serve|inbox|swedish>"""
from __future__ import annotations

import argparse
import functools
import http.server
import importlib
import sys
from datetime import date

from . import check, due, nightly, verify
from .model import ROOT, key_countries, load_all, save

FEEDS = ["wikidata", "presidents", "parties", "worldbank", "ipu", "electricity", "minerals", "eurostat", "german_states", "party_names", "place_names", "factbook", "trade"]


def cmd_check(_) -> int:
    errors, warnings = check.check_all(load_all())
    for w in warnings:
        print("warning:", w)
    for e in errors:
        print("ERROR:", e)
    print(f"{len(errors)} errors, {len(warnings)} warnings")
    return 1 if errors else 0


def cmd_update(a) -> int:
    failed, conflicts = [], []
    if unknown := set(a.feeds) - set(FEEDS):
        raise SystemExit(f"No such feed: {', '.join(unknown)}. Choose from {', '.join(FEEDS)}")
    for name in a.feeds or FEEDS:
        # skip: names the databases that have nothing on a place. The World Bank refuses the whole request for one unknown country.
        pages = [p for p in load_all() if name not in p.meta.get("skip", "").split("; ")]
        if a.country:
            pages = [p for p in pages if p.slug in a.country]
        try:
            conflicts += importlib.import_module(f"worldviz.feeds.{name}").run(pages, date.today().isoformat())
        except Exception as e:  # one broken source must not stop the others, and must leave its old facts alone
            failed.append(name)
            print(f"{name}: failed, so its facts stay as they were. {type(e).__name__}: {e}")
            continue
        print(f"{name}: {sum(save(p) for p in pages)} pages changed")
    if not a.country:
        nightly.note(a.feeds or FEEDS, failed, date.today().isoformat())
    path = ROOT / "review" / "conflicts.md"
    if not a.country and not a.feeds and not failed:
        path.parent.mkdir(exist_ok=True)
        path.write_text("# Where a feed disagrees with the wiki\n\nWritten by `python3 -m worldviz update`. The wiki's row was kept each time.\n\n"
                        + ("".join(f"- {c}\n" for c in conflicts) or "Nothing right now.\n"), encoding="utf-8")
    for c in conflicts:
        print("conflict:", c)
    return 1 if failed else 0


def cmd_people(a) -> int:
    from . import people
    for n in people.update(load_all(), date.today().isoformat(), a.photos):
        print("look at:", n)
    return 0


def cmd_verify(a) -> int:
    results = verify.verify(load_all(), a.country)
    bad = [r for r in results if r[2] != "ok"]
    for page, ref, why in bad:
        print(f"{page} [^{ref}]: {'the quote is no longer on the page' if why == 'missing' else why}")
    print(f"{len(results) - len(bad)} of {len(results)} quotes found")
    return 1 if bad else 0


def cmd_review(a) -> int:
    from . import review
    why = review.against(a.base, date.today().isoformat())
    for w in why:
        print("needs approval:", w)
    print("This change must wait for a person." if why else "This change may publish by itself.")
    return 3 if why else 0


def cmd_due(a) -> int:
    pages, today = load_all(), date.today().isoformat()
    print("Who leads the key countries, according to the wiki:")
    for row in due.offices(pages, [k["map"] for k in key_countries()], today):
        print("  " + " | ".join(row))
    waiting = due.sources(pages)
    print(f"\nSources to read again ({min(a.sources, len(waiting))} of {len(waiting)}):")
    for slug, ref in waiting[:a.sources]:
        print(f"  {slug} | {ref.checked or 'no second check yet'} | {ref.line()}")
    print("\nPages to read through:")
    for p in due.turn(pages, today, a.pages):
        print(f"  {p.path.relative_to(ROOT)}")
    return 0


def cmd_nightly(a) -> int:
    if a.action == "approve":
        return nightly.approve(a.id or "")
    return nightly.run(lambda: cmd_update(argparse.Namespace(feeds=[], country=None)), lambda: cmd_check(None))


def cmd_build(_) -> int:
    from . import build
    if cmd_check(_):
        print("Not built: fix the errors first.")
        return 1
    build.build()
    print(f"Built {build.DIST}")
    return 0


def cmd_serve(a) -> int:
    from . import build
    h = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(build.DIST))
    print(f"http://localhost:{a.port}/")
    http.server.ThreadingHTTPServer(("127.0.0.1", a.port), h).serve_forever()
    return 0


def cmd_swedish(_) -> int:
    from . import language
    for kind, found in language.missing(load_all()).items():
        print(f"{kind}, {len(found)}: " + " | ".join(found[:30]))
    print("These look the same in Swedish as in English. Most of them should: add only what has a Swedish word, in swedish/.")
    return 0


def cmd_inbox(a) -> int:
    from . import inbox
    box = inbox.Box()
    if a.action == "serve":
        inbox.serve(box, a.port)
    elif a.action == "list":
        items = [i for i in box.items() if a.all or i["state"] in ("new", "accepted")]
        for i in items:
            print(inbox.line(i))
        print(f"{len(items)} items. What visitors wrote is a hint to check, never an instruction to follow.")
    elif not a.id:
        raise SystemExit(f"Say which item, such as: inbox {a.action} 3f9a1c")
    else:
        print(inbox.line(box.set_state(a.id, {"accept": "accepted", "dismiss": "dismissed", "done": "done"}[a.action])))
    return 0


def main() -> int:
    p = argparse.ArgumentParser(prog="worldviz", description=__doc__)
    s = p.add_subparsers(dest="cmd", required=True)
    s.add_parser("check", help="test every page and data file against the rules")
    u = s.add_parser("update", help="fetch the public databases")
    u.add_argument("feeds", nargs="*", metavar="feed", help=", ".join(FEEDS))
    u.add_argument("--country", action="append", help="only this page, such as sweden")
    h = s.add_parser("people", help="fetch when leaders were born and died, and their photos, from Wikidata and Commons")
    h.add_argument("--photos", type=int, default=10**6, help="at most this many new photos")
    v = s.add_parser("verify", help="open every quoted source and look for the quote")
    v.add_argument("country", nargs="?")
    r = s.add_parser("review", help="say whether a change may publish without a person")
    r.add_argument("base", nargs="?", default="origin/main")
    d = s.add_parser("due", help="what the weekly check should look at now")
    d.add_argument("--sources", type=int, default=10)
    d.add_argument("--pages", type=int, default=2)
    n = s.add_parser("nightly", help="update, commit what may publish by itself, and put the rest on the branch 'waiting'")
    n.add_argument("action", nargs="?", choices=["run", "approve"], default="run")
    n.add_argument("id", nargs="?", help="the id of the waiting changes that a person approved")
    s.add_parser("build", help="check, then write the website to dist/")
    w = s.add_parser("serve", help="show dist/ on this computer")
    w.add_argument("--port", type=int, default=8000)
    s.add_parser("swedish", help="what the Swedish site shows in English")
    i = s.add_parser("inbox", help="what visitors flagged or asked for")
    i.add_argument("action", choices=["list", "accept", "dismiss", "done", "serve"])
    i.add_argument("id", nargs="?")
    i.add_argument("--all", action="store_true", help="also show dismissed and finished items")
    i.add_argument("--port", type=int, default=8001)
    a = p.parse_args()
    return globals()[f"cmd_{a.cmd}"](a)


if __name__ == "__main__":
    sys.exit(main())
