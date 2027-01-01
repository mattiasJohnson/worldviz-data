from __future__ import annotations

import json
import os
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

LONGEST_WAIT = 90
# Wikimedia lets a program fetch many photos only when it says where it comes from: WORLDVIZ_AGENT can hold that.
AGENT = os.environ.get("WORLDVIZ_AGENT") or "WorldVizBot/1.0 (open geopolitics wiki)"


def get(url: str, accept: str = "*/*", tries: int = 3, form: dict | None = None) -> bytes:
    for n in range(tries):
        try:
            req = urllib.request.Request(url, urllib.parse.urlencode(form).encode() if form else None, headers={"User-Agent": AGENT, "Accept": accept})
            with urllib.request.urlopen(req, timeout=45) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code not in (429, 500, 502, 503, 504) or n == tries - 1:
                raise
            wait = e.headers.get("Retry-After", "")
            pause = int(wait) if wait.isdigit() else 3 * 2**n
            if e.code == 429 and url.startswith("https://query.wikidata.org/"):  # it allows one question a minute when busy
                pause = max(pause, 65)
            if pause > LONGEST_WAIT:  # do as the server asks: come back later rather than knock again
                raise
            time.sleep(pause)
        except (urllib.error.URLError, TimeoutError):
            if n == tries - 1:
                raise
            time.sleep(3 * 2**n)
    raise AssertionError("unreachable")


def get_json(url: str, tries: int = 3, form: dict | None = None):
    """`form` is sent along as a form, for a question too long to fit in an address."""
    return json.loads(get(url, "application/json", tries, form))


def save_to(url: str, path: Path) -> None:
    """For files too large to hold in memory."""
    req = urllib.request.Request(url, headers={"User-Agent": AGENT})
    with urllib.request.urlopen(req, timeout=120) as r, path.open("wb") as f:
        shutil.copyfileobj(r, f, 1 << 20)
