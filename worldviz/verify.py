"""Opens the sources again and looks for the quoted words."""
from __future__ import annotations

import re
import unicodedata
import urllib.error

from . import htmltext
from .model import Page, Ref
from .net import get


def plain(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).translate({0x2019: "'", 0x2018: "'", 0x201C: '"', 0x201D: '"', 0x2013: "-", 0x2014: "-"})
    s = re.sub(r"\[\s*[a-z0-9]+\s*\]", " ", s)  # Wikipedia's own footnote marks
    return re.sub(r"[^\w]+", " ", s).strip().lower()


def found(ref: Ref, body: str) -> bool:
    """Every part of the quote is on the page. '...' in a quote marks skipped words."""
    text = f" {plain(htmltext.text(body))} "
    parts = [plain(p) for p in re.split(r"\.\.\.|…", ref.quote)]
    return all(f" {p} " in text for p in parts if p) and any(parts)


def verify(pages: list[Page], only: str | None = None, fetch=get) -> list[tuple[str, str, str]]:
    """(page, footnote, result) where result is ok, missing or a reason it could not be read."""
    out, seen = [], {}
    for page in pages:
        if only and page.slug != only:
            continue
        for ref in page.refs.values():
            if not ref.quote:
                continue
            if ref.url not in seen:
                try:
                    seen[ref.url] = fetch(ref.url).decode("utf-8", "replace")
                except (urllib.error.URLError, OSError) as e:
                    seen[ref.url] = e
            body = seen[ref.url]
            out.append((page.slug, ref.id, f"could not open: {body}" if not isinstance(body, str) else "ok" if found(ref, body) else "missing"))
    return out
