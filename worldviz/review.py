"""Decides whether a change may publish by itself or has to wait for a person."""
from __future__ import annotations

import subprocess
from pathlib import Path

from .model import ROOT, Page, holder, load, parse

LIMIT = 20  # rows a single update may remove from one page


def reasons(old: Page | None, new: Page | None, today: str) -> list[str]:
    if old is None:
        return [] if new is None else [f"{new.name}: new page"]
    if new is None:
        return [f"{old.name}: page removed"]
    out = []
    for section in ("Real power", "Head of state", "Head of government"):
        a, b = holder(old, section, today), holder(new, section, today)
        if (a and a["Name"]) != (b and b["Name"]):
            out.append(f"{new.name}: {section.lower()} changes from {a['Name'] if a else 'nobody'} to {b['Name'] if b else 'nobody'}")
    own = lambda p, s: [r for r in p.tables.get(s, []) if not r["By"].startswith("feed:")]
    for section in set(old.tables) | set(new.tables):
        if section == "Disputed places" and old.tables.get(section) != new.tables.get(section):
            out.append(f"{new.name}: disputed places change")
        elif section == "Presidential elections" and [(x["Date"], x["Winner"]) for x in old.tables.get(section, [])] != [(x["Date"], x["Winner"]) for x in new.tables.get(section, [])]:
            out.append(f"{new.name}: the winner of a presidential election changes or is new")
        elif own(old, section) != own(new, section):
            out.append(f"{new.name}: rows written by an agent or a person change in {section}")
        gone = len(old.tables.get(section, [])) - len(new.tables.get(section, []))
        if gone > LIMIT:
            out.append(f"{new.name}: {gone} rows disappear from {section}")
    for k in ("name", "map", "from", "to"):
        if old.meta.get(k) != new.meta.get(k):
            out.append(f"{new.name}: '{k}' changes")
    return out


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True)


def against(base: str, today: str) -> list[str]:
    return [w for why in by_file(base, today).values() for w in why]


def by_file(base: str, today: str) -> dict[str, list[str]]:
    """The files that must wait for a person, each with the reasons."""
    if git("rev-parse", "--verify", "--quiet", base + "^{commit}").returncode:
        raise SystemExit(f"Cannot compare with '{base}': git does not know it here. Fetch it first.")
    out: dict[str, list[str]] = {}
    # paths are read from this folder, which may be the top of the repository or a folder in it
    then = set(git("ls-tree", "-r", "--name-only", base, "wiki/", "borders/").stdout.split("\n")) - {""}
    now = {str(p.relative_to(ROOT)) for d in ("wiki", "borders") for p in (ROOT / d).rglob("*") if p.is_file()}
    for f in sorted(then | now):
        before = git("show", f"{base}:./{f}").stdout if f in then else None
        if f.startswith("borders/"):
            if f not in then or f not in now or before != (ROOT / f).read_text(encoding="utf-8"):
                out[f] = [f"{f}: border data changes"]
        elif f.startswith(("wiki/countries/", "wiki/territories/", "wiki/regions/", "wiki/relations/")) or f == "wiki/disputed.md":
            if why := reasons(parse(before, Path(f)) if before is not None else None, load(ROOT / f) if f in now else None, today):
                out[f] = why
    return out
