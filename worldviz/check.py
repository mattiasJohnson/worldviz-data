"""Rules every fact must meet. An error blocks the site build; a warning does not."""
from __future__ import annotations

import csv
import re
from datetime import date
from urllib.parse import urlparse

from .model import DATA, DELEGATES, KEYS, SERIES, TABLES, Page, refs_in

DATE = re.compile(r"^\d{4}(-\d{2}(-\d{2})?)?$")
BY = re.compile(r"^(feed:[a-z0-9-]+|agent|human)$")
LEVELS = ("national", "regional", "local")
POSITIONS = ("far left", "left", "centre-left", "centre", "centre-right", "right", "far right")
CERTAINTY = ("confirmed", "expected", "deadline")  # deadline: the latest day the law allows
OPTIONAL = ("To", "Office", "Share", "World share", "Note")
MAY_BE_EMPTY = {("People", "Year"), ("Leaders' parties", "From"), ("Basics", "Unit"), ("Basics", "Year")}
# The groups of countries the map can show. A new one also needs its name in the website's app.js.
GROUPS = ("NATO", "Warsaw Pact", "European Union", "G7", "G20", "BRICS", "Shanghai Cooperation Organisation", "CSTO", "Eurasian Economic Union",
          "OPEC", "Arab League", "Gulf Cooperation Council", "African Union", "ASEAN", "Mercosur")
NUMBER = re.compile(r"^-?\d+(\.\d+)?$")


def real_date(s: str) -> bool:
    if not DATE.match(s):
        return False
    y, m, d = (s.split("-") + ["1", "1"])[:3]
    try:
        date(int(y), int(m), int(d))
    except ValueError:
        return False
    return True


def before(a: str, b: str) -> bool:
    """a is strictly before b, as far as the two dates' precision can tell."""
    n = min(len(a), len(b))
    return a[:n] < b[:n]


def check_page(page: Page) -> tuple[list[str], list[str]]:
    err, warn = list(page.problems), []
    if page.kind != "other":
        for k in ("name", "map", "from", *(["country"] if page.kind == "region" else [])):
            if not page.meta.get(k):
                err.append(f"front matter needs '{k}'")
        for k in ("from", "to"):
            if page.meta.get(k) and not real_date(page.meta[k]):
                err.append(f"front matter '{k}' is not a date")
    if page.kind == "territory" and not any(not r["To"] for r in page.tables.get("Governed by", [])):
        err.append("a territory needs a row in 'Governed by' that is still in force")
    today = date.today().isoformat()
    used: set[str] = set()
    for ln in page.lines:
        if not ln.startswith(("|", "[^")):
            used.update(refs_in(ln))
    for section, rows in page.tables.items():
        seen = set()
        for row in rows:
            at = f"{section}, {row.get('Name') or row.get('Election') or row.get('Party') or row.get('Group') or row.get('Fact') or row.get('Resource') or row.get('Place') or row.get('Date') or row.get('Country')}"
            for col in TABLES[section]:
                if not row[col] and col not in OPTIONAL and (section, col) not in MAY_BE_EMPTY:
                    err.append(f"{at}: '{col}' is empty")
            ids = refs_in(row["Ref"])
            used.update(ids)
            if not ids:
                err.append(f"{at}: no source")
            for i in ids:
                if i not in page.refs:
                    err.append(f"{at}: source [^{i}] is not defined on the page")
            if not BY.match(row["By"]):
                err.append(f"{at}: 'By' must be agent, human or feed:<name>")
            for col in ("From", "To"):
                if row.get(col):
                    if not real_date(row[col]):
                        err.append(f"{at}: '{col}' is not a date: {row[col]}")
                    elif row[col] > today:
                        err.append(f"{at}: '{col}' is in the future")
            if row.get("From") and row.get("To") and before(row["To"], row["From"]):
                err.append(f"{at}: ends before it starts")
            if section == "Party positions" and not set(row["Position"].split(" to ")) <= set(POSITIONS):
                err.append(f"{at}: 'Position' must be one of {', '.join(POSITIONS)}, or a span such as 'centre to centre-right'")
            if section == "Memberships" and row["Group"] not in GROUPS:
                err.append(f"{at}: 'Group' must be one of {', '.join(GROUPS)}")
            if section == "Presidential elections" and (not real_date(row["Date"]) or row["Date"] > today):
                err.append(f"{at}: 'Date' must be a day that has passed: {row['Date']}")
            if section == "Upcoming elections":
                if not real_date(row["Date"]):
                    err.append(f"{at}: 'Date' is not a date: {row['Date']}")
                elif row["Date"] < today[: len(row["Date"])]:
                    warn.append(f"{at}: has passed, so move its result to the other tables and remove it here")
                if row["Level"] not in LEVELS:
                    err.append(f"{at}: 'Level' must be one of {', '.join(LEVELS)}")
                if row["Certainty"] not in CERTAINTY:
                    err.append(f"{at}: 'Certainty' must be one of {', '.join(CERTAINTY)}")
            for col in ("Seats", "Value", "Share", "World share"):
                if not row.get(col) or section == "Basics" and row["Fact"] == "Capital":
                    continue
                # sources on armies often give only a range, such as 40000-50000
                if not all(NUMBER.match(v) for v in (row[col].split("-") if section == "Defence" else [row[col]])):
                    err.append(f"{at}: '{col}' must be a plain number")
            if row.get("Name", "").startswith("=") and (section != "Real power" or row["Name"] not in DELEGATES):
                err.append(f"{at}: unknown reference to another table")
            key = tuple(row[k] for k in KEYS[section])
            if key in seen:
                err.append(f"{at}: two rows for {' '.join(key)}")
            seen.add(key)
        if section in ("Real power", "Head of state", "Head of government", "Governed by"):
            who = "Country" if section == "Governed by" else "Name"
            for a, b in zip(rows, rows[1:]):
                if before(b["From"], a["From"]):
                    err.append(f"{section}: rows are not in date order at {b[who]}")
                elif not a["To"]:
                    err.append(f"{section}: {a[who]} has no end date but {b[who]} follows")
                elif before(b["From"], a["To"]):
                    warn.append(f"{section}: {a[who]} and {b[who]} overlap")
    for ref in page.refs.values():
        u = urlparse(ref.url)
        if u.scheme != "https" or not u.netloc:
            err.append(f"source [^{ref.id}] needs a full https link")
        if ref.checked > today:
            err.append(f"source [^{ref.id}] was checked in the future")
        if not ref.by.startswith("feed:") and not ref.quote:
            err.append(f"source [^{ref.id}] needs a quote from the source that supports the fact")
        if not ref.checked:
            warn.append(f"source [^{ref.id}] has not had its second check, so its facts stay off the map")
        if ref.id not in used:
            warn.append(f"source [^{ref.id}] is not used")
    return err, warn


def check_series(folder=None) -> list[str]:
    err = []
    for path in sorted((folder or DATA / "series").glob("*.csv")):
        with path.open(encoding="utf-8", newline="") as f:
            rows = csv.DictReader(f)
            if rows.fieldnames != SERIES:
                err.append(f"{path.name}: columns must be {', '.join(SERIES)}")
                continue
            seen = set()
            for n, r in enumerate(rows, 2):
                try:
                    float(r["value"])
                    ok = r["source"].startswith("https://") and real_date(r["retrieved"]) and re.match(r"^\d{4}$", r["year"])
                except (ValueError, TypeError):
                    ok = False
                if not ok:
                    err.append(f"{path.name} line {n}: needs a year, a number, an https source and a retrieval date")
                if (r["country"], r["year"]) in seen:
                    err.append(f"{path.name} line {n}: repeats {r['country']} {r['year']}")
                seen.add((r["country"], r["year"]))
    return err


def check_all(pages: list[Page]) -> tuple[list[str], list[str]]:
    errors, warnings = check_series(), []
    names: dict[str, str] = {}
    for p in pages:
        e, w = check_page(p)
        errors += [f"{p.path.name}: {x}" for x in e]
        warnings += [f"{p.path.name}: {x}" for x in w]
        if p.slug in names:
            errors.append(f"{p.path.name}: another page already uses this file name")
        names[p.slug] = p.path.name
        if p.kind == "region" and p.meta.get("country") != p.path.parent.name:
            errors.append(f"{p.path.name}: 'country' must match its folder, {p.path.parent.name}")
    states = [p for p in pages if p.kind != "other"]
    for i, a in enumerate(states):
        for b in states[i + 1:]:
            if a.meta.get("map") == b.meta.get("map"):
                if a.meta.get("from", "") < (b.meta.get("to") or "9999") and b.meta.get("from", "") < (a.meta.get("to") or "9999"):
                    errors.append(f"{a.path.name} and {b.path.name} claim the same shape at the same time")
    from . import language, people  # it reads dates with this module, so it is loaded here
    wrong, odd = people.check(pages)
    return errors + wrong + language.check(), warnings + odd
