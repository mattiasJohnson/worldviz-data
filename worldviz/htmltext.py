"""Plain text and tables out of a web page. A real parser, because attributes may hold '<' and '>'."""
from __future__ import annotations

import re
from html.parser import HTMLParser

SKIP = {"script", "style", "sup"}


class _Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.skip = 0
        self.tables: list[list[list[str]]] = []
        self.open: list[list[list[tuple[int, list[str]]]]] = []  # tables being read: rows of (columns spanned, text pieces)

    def handle_starttag(self, tag, attrs):
        self.out.append(" ")
        if tag in SKIP:
            self.skip += 1
        elif tag == "table":
            self.open.append([])
        elif self.open and tag == "tr":
            self.open[-1].append([])
        elif self.open and tag in ("td", "th"):
            if not self.open[-1]:
                self.open[-1].append([])
            span = dict(attrs).get("colspan") or "1"
            self.open[-1][-1].append((int(span) if span.isdigit() else 1, []))

    def handle_startendtag(self, tag, attrs):  # <br/> and friends open nothing
        self.handle_data(" ")

    def handle_endtag(self, tag):
        self.out.append(" ")
        if tag in SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag == "table" and self.open:
            done = self.open.pop()
            self.tables.append([[squash("".join(c)) for span, c in r for _ in range(min(span, 50))] for r in done if r])

    def handle_data(self, data):
        if self.skip:
            return
        self.out.append(data)
        for t in self.open[-1:]:
            if t and t[-1]:
                t[-1][-1][1].append(data)


def squash(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip()


def read(page: str) -> _Text:
    p = _Text()
    p.feed(page)
    p.close()
    return p


def text(page: str) -> str:
    return squash("".join(read(page).out))


def tables(page: str) -> list[list[list[str]]]:
    return read(page).tables


def table_with(page: str, *headings: str) -> list[dict]:
    """The first table whose heading row has all of these columns, as a list of rows by column name."""
    for t in tables(page):
        head = t[0] if t else []
        if all(h in head for h in headings):
            return [dict(zip(head, r)) for r in t[1:] if len(r) == len(head)]
    raise ValueError(f"no table with the columns {', '.join(headings)}: the page's layout may have changed")
