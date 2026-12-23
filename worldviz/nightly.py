"""One unattended update: commit what may publish by itself, and set the rest aside for a person.

It works on `main` in a clean clone and only makes commits. Pushing is left to whoever runs it:
the GitHub job does that, and so can a server.

    main       gets every page that `review` lets through
    waiting    main plus the pages that must wait, with an id for exactly these changes

WORLDVIZ_REPORT names a file for what is waiting, written for the owner to read.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Callable
from datetime import date
from pathlib import Path

from .model import ROOT
from .review import by_file, git

LAST = ROOT / "review" / "last-run.json"
SILENT = 7  # days a database may fail before the run counts as failed
MARK = "Waiting-Id: "


def note(feeds: list[str], failed: list[str], today: str) -> None:
    """Writes down when each database last answered."""
    was = json.loads(LAST.read_text(encoding="utf-8"))["answered"] if LAST.exists() else {}
    was |= {f: today for f in feeds if f not in failed}
    LAST.parent.mkdir(exist_ok=True)
    LAST.write_text(json.dumps({"date": max(was.values(), default=""), "answered": dict(sorted(was.items()))}, indent=1) + "\n", encoding="utf-8")


def silent(today: str) -> list[str]:
    answered = json.loads(LAST.read_text(encoding="utf-8"))["answered"] if LAST.exists() else {}
    return [f"{f} has not answered since {d}" for f, d in answered.items() if (date.fromisoformat(today) - date.fromisoformat(d)).days > SILENT]


def do(*args: str) -> str:
    r = git(*args)
    if r.returncode:
        raise SystemExit(f"git {' '.join(args[:3])} failed: {r.stderr.strip()}")
    return r.stdout


def identity(diff: str) -> str:
    """The same for the same changes, whatever day they were found and wherever they sit in the file."""
    lines = [re.sub(r"\(checked [^)]*\)", "", x) for x in diff.split("\n") if x[:1] in "+-"]
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:10]


def commit(message: str) -> bool:
    do("add", "-A", ".")
    if not git("diff", "--cached", "--quiet").returncode:
        return False
    do("commit", "-q", "-m", message)
    return True


def restore(base: str, files: list[str]) -> None:
    for f in files:
        if git("cat-file", "-e", f"{base}:./{f}").returncode:
            (ROOT / f).unlink(missing_ok=True)
        else:
            do("checkout", base, "--", f)


def run(update: Callable[[], int], check: Callable[[], int]) -> int:
    today = date.today().isoformat()
    if do("status", "--porcelain", "."):
        raise SystemExit("There are changes that are not committed. Commit or remove them first.")
    base, branch = do("rev-parse", "HEAD").strip(), do("rev-parse", "--abbrev-ref", "HEAD").strip()
    update()
    if check():
        print("Nothing was committed: the update broke a rule.")
        return 1
    held = by_file(base, today)
    kept = {f: (ROOT / f).read_text(encoding="utf-8") if (ROOT / f).exists() else None for f in held}
    restore(base, list(held))
    if check():
        print("Nothing was committed: without the pages that must wait, the rest breaks a rule.")
        return 1
    print("Committed." if commit(f"Update from the public databases, {today}") else "No news.")

    report = Path(p) if (p := os.environ.get("WORLDVIZ_REPORT")) else None
    git("branch", "-D", "waiting")
    if held:
        do("checkout", "-q", "-b", "waiting")
        for f, text in kept.items():
            (ROOT / f).unlink(missing_ok=True) if text is None else (ROOT / f).write_text(text, encoding="utf-8")
        do("add", "-A", ".")
        id = identity(do("diff", "--cached", "--no-color"))
        why = "\n".join(f"- {w}" for ws in held.values() for w in ws)
        do("commit", "-q", "-m", f"Waiting for approval, {today}\n\n{why}\n\n{MARK}{id}")
        do("checkout", "-q", branch)
        print(f"Waiting for a person ({id}):\n{why}")
        if report:
            report.write_text(json.dumps({"id": id, "why": why}, ensure_ascii=False), encoding="utf-8")
    late = silent(today)
    for x in late:
        print("ERROR:", x)
    return 4 if late else 0  # 4: the work is done and may be pushed, but somebody should look


def approve(id: str) -> int:
    """Brings `waiting` into the current branch, if it still holds exactly what the person approved."""
    ref = next((r for r in ("origin/waiting", "waiting") if not git("rev-parse", "--verify", "--quiet", r).returncode), None)
    if not re.fullmatch(r"[0-9a-f]{10}", id) or not ref or f"{MARK}{id}" not in do("log", "-1", "--format=%B", ref).split("\n"):
        print("These changes are no longer the ones that wait. Look at the newest list.")
        return 1
    if git("merge", "--no-edit", "-m", f"Publish approved changes ({id})", ref).returncode:
        git("merge", "--abort")
        print("The same pages changed in the meantime. The next nightly run makes a new list.")
        return 1
    print("Merged.")
    return 0
