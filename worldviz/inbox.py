"""Takes visitors' flags and relation requests and keeps them for the owner.

Nothing here changes a page, runs an agent or costs money. An item only waits in a file until
the owner accepts or dismisses it, on the /inbox/ page or with `python3 -m worldviz inbox`.

    WORLDVIZ_INBOX        file for the items, outside any public folder (default: inbox/items.json)
    WORLDVIZ_INBOX_TOKEN  the owner's password for the /inbox/ page; without it that page is off
    WORLDVIZ_INBOX_KEY    shared with the website's Cloudflare worker: only requests that carry it are answered, and
                          the visitor's address that comes with them is believed
    WORLDVIZ_PROXY=1      without that worker: set behind a reverse proxy that sets X-Forwarded-For, so limits count real visitors
"""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import os
import secrets
import threading
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from .model import ROOT, load_all

STATES = ("new", "accepted", "dismissed", "done")
MOST_OPEN = 2000      # new items kept; after that the inbox says it is full
PER_HOUR = 10         # sent by one visitor
LOGINS_PER_HOUR = 10
LONGEST_BODY = 4096
esc = lambda s: html.escape(str(s), quote=True)


class Refused(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status


def clean(value, longest: int) -> str:
    """Text on one line, without control characters."""
    if not isinstance(value, str):
        raise Refused(400, "Something is missing.")
    return " ".join("".join(c if c.isprintable() else " " for c in value).split())[:longest]


def line(i: dict) -> str:
    what = f"relations: {i['a']} and {i['b']} (asked {i['count']} times)" if i["kind"] == "relation" else f"flag on {i['page']}: [{i['what']}] {i['why']}"
    return f"{i['id']}  {i['when']}  {i['state']:<9}  {what}"


class Box:
    def __init__(self, path: Path | None = None, pages=None):
        self.path = path or Path(os.environ.get("WORLDVIZ_INBOX", ROOT / "inbox" / "items.json"))
        self.lock = threading.Lock()
        pages = load_all() if pages is None else pages
        self.pages = {p.slug for p in pages}
        self.countries = {p.slug for p in pages if p.kind == "country"}

    def items(self) -> list[dict]:
        return json.loads(self.path.read_text(encoding="utf-8")) if self.path.exists() else []

    def _save(self, items: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        new = self.path.with_suffix(".new")
        new.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
        new.replace(self.path)  # all or nothing, so a crash cannot leave half a file

    def _add(self, items: list[dict], item: dict) -> dict:
        if sum(i["state"] == "new" for i in items) >= MOST_OPEN:
            raise Refused(503, "The inbox is full right now. Please try again another day.")
        item = {"id": secrets.token_hex(3), "when": datetime.now(timezone.utc).date().isoformat(), "state": "new", **item}
        self._save([*items, item])
        return item

    def flag(self, page, what, why) -> dict:
        page, what, why = clean(page, 80), clean(what, 300), clean(why, 600)
        if page not in self.pages:
            raise Refused(400, "There is no such page.")
        if len(why) < 5:
            raise Refused(400, "Please say in a few words what is wrong.")
        with self.lock:
            items = self.items()
            for i in items:
                if i["state"] == "new" and i["kind"] == "flag" and (i["page"], i["what"], i["why"]) == (page, what, why):
                    return i
            return self._add(items, {"kind": "flag", "page": page, "what": what, "why": why})

    def relation(self, a, b) -> dict:
        a, b = sorted((clean(a, 80), clean(b, 80)))
        if a == b or not {a, b} <= self.countries:
            raise Refused(400, "Choose two different countries from the list.")
        if f"{a}--{b}" in self.pages:
            raise Refused(409, "That page already exists.")
        with self.lock:
            items = self.items()
            for i in items:
                if i["kind"] == "relation" and (i["a"], i["b"]) == (a, b):  # asking again only raises the count, even once dismissed
                    i["count"] += 1
                    self._save(items)
                    return i
            return self._add(items, {"kind": "relation", "a": a, "b": b, "count": 1})

    def set_state(self, id: str, state: str) -> dict:
        if state not in STATES:
            raise Refused(400, "No such state.")
        with self.lock:
            items = self.items()
            for i in items:
                if i["id"] == id:
                    i["state"] = state
                    self._save(items)
                    return i
        raise Refused(404, f"There is no item {id}.")


class Limit:
    """At most `most` events an hour for each key. Kept in memory only."""

    def __init__(self, most: int, now=time.monotonic):
        self.most, self.now, self.seen, self.lock = most, now, defaultdict(deque), threading.Lock()

    def allow(self, key: str) -> bool:
        with self.lock:
            t = self.now()
            if len(self.seen) > 10000:
                self.seen = defaultdict(deque, {k: q for k, q in self.seen.items() if q and q[-1] > t - 3600})
            q = self.seen[key]
            while q and q[0] <= t - 3600:
                q.popleft()
            if len(q) >= self.most:
                return False
            q.append(t)
            return True


PAGE = """<!DOCTYPE html><html lang="en"><meta charset="utf-8"><title>Inbox</title><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex">
<style>:root{color-scheme:light dark}body{font:17px/1.5 system-ui,sans-serif;max-width:720px;margin:auto;padding:16px}article{border-top:1px solid #8886;padding:14px 0}p{margin:4px 0;overflow-wrap:anywhere}
small{opacity:.75}button,input{font:inherit;min-height:44px;padding:0 16px;border-radius:9px;border:1px solid #888;margin:6px 6px 0 0}</style><h1>Inbox</h1>%s</html>"""


def owner_page(items: list[dict], key: str) -> str:
    def one(i):
        about = (f"<b>Relations between {esc(i['a'])} and {esc(i['b'])}</b><p>Times asked for: {i['count']}</p>" if i["kind"] == "relation"
                 else f"<b>Flag on {esc(i['page'])}</b><p>{esc(i['what'])}</p><p>“{esc(i['why'])}”</p>")
        buttons = "".join(f'<button name="state" value="{s}">{t}</button>' for s, t in (("accepted", "Accept"), ("dismissed", "Dismiss"), ("done", "Done")) if s != i["state"])
        return f'<article>{about}<small>{i["when"]}, {i["state"]}</small><form method="post" action="act"><input type="hidden" name="id" value="{i["id"]}"><input type="hidden" name="key" value="{key}">{buttons}</form></article>'
    open_ = [i for i in reversed(items) if i["state"] in ("new", "accepted")]
    open_.sort(key=lambda i: i["state"] != "new")
    return PAGE % ("<p>Accepting puts an item on the list for the next agent run. It starts nothing by itself.</p>" + ("".join(map(one, open_)) or "<p>Nothing is waiting.</p>"))


LOGIN = PAGE % '<form method="post" action="login"><label>Password<br><input type="password" name="token" autocomplete="current-password" required></label><button>Open</button></form>'


def handler(box: Box, token: str, proxied: bool, shared: str = ""):
    sends, logins = Limit(PER_HOUR), Limit(LOGINS_PER_HOUR)
    sign = lambda what: hmac.new(token.encode(), what.encode(), hashlib.sha256).hexdigest()

    class Handler(BaseHTTPRequestHandler):
        server_version, sys_version, timeout = "inbox", "", 15

        def log_message(self, *_):  # visitors' addresses are not written down
            pass

        def ours(self) -> bool:
            return not shared or hmac.compare_digest(self.headers.get("X-Worldviz-Key", "").encode(), shared.encode())

        def visitor(self) -> str:
            if shared:
                return self.headers.get("X-Worldviz-Visitor", "")
            # the last address is the one our own proxy added; earlier ones can be made up
            return (self.headers.get("X-Forwarded-For", "").split(",")[-1].strip() if proxied else "") or self.client_address[0]

        def reply(self, status: int, body, **headers):
            is_page = isinstance(body, str)
            data = (body if is_page else json.dumps(body)).encode()
            self.send_response(status)
            for k, v in {"Content-Type": "text/html; charset=utf-8" if is_page else "application/json", "Content-Length": len(data), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                         "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'", **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
                self.send_header(k, str(v))
            self.end_headers()
            self.wfile.write(data)

        def owner(self) -> bool:
            try:
                c = SimpleCookie(self.headers.get("Cookie", "")).get("inbox")
            except CookieError:
                return False
            return bool(token and c and hmac.compare_digest(c.value.encode(), sign("cookie").encode()))

        def body(self) -> str:
            n = self.headers.get("Content-Length", "")
            if not n.isdigit() or int(n) > LONGEST_BODY:
                raise Refused(413, "That is too long.")
            try:
                return self.rfile.read(int(n)).decode("utf-8")
            except UnicodeDecodeError:
                raise Refused(400, "That could not be read.") from None

        def do_GET(self):
            if self.path != "/inbox/" or not token or not self.ours():
                return self.reply(404, {"error": "Not found."})
            self.reply(200, owner_page(box.items(), sign("form")) if self.owner() else LOGIN)

        def do_POST(self):
            try:
                if not self.ours():
                    raise Refused(404, "Not found.")
                self.route()
            except Refused as e:
                self.reply(e.status, {"error": str(e)})

        def route(self):
            what = self.path.removeprefix("/inbox/")
            if what in ("flag", "relation"):
                # a form on another site cannot send this type without the browser asking first, and nothing here says yes
                if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                    raise Refused(415, "Send JSON.")
                try:
                    d = json.loads(self.body())
                except ValueError:
                    raise Refused(400, "That could not be read.") from None
                if not isinstance(d, dict):
                    raise Refused(400, "That could not be read.")
                if d.get("website"):  # a field people cannot see: only bots fill it in
                    return self.reply(200, {"ok": True})
                if not sends.allow(self.visitor()):
                    raise Refused(429, "That is a lot at once. Please try again in an hour.")
                box.flag(d.get("page"), d.get("what"), d.get("why")) if what == "flag" else box.relation(d.get("a"), d.get("b"))
                return self.reply(200, {"ok": True})
            if what not in ("login", "act") or not token:
                raise Refused(404, "Not found.")
            f = {k: v[0] for k, v in parse_qs(self.body()).items()}
            if what == "login":
                if not logins.allow(self.visitor()):
                    raise Refused(429, "Too many tries. Wait an hour.")
                if not hmac.compare_digest(f.get("token", "").encode(), token.encode()):
                    return self.reply(403, LOGIN)
                secure = "; Secure" if proxied or shared else ""
                return self.reply(303, "", Location="/inbox/", Set_Cookie=f"inbox={sign('cookie')}; Path=/inbox/; Max-Age=2592000; HttpOnly; SameSite=Strict{secure}")
            if not self.owner() or not hmac.compare_digest(f.get("key", "").encode(), sign("form").encode()):
                raise Refused(403, "Log in first.")
            box.set_state(f.get("id", ""), f.get("state", ""))
            self.reply(303, "", Location="/inbox/")

    return Handler


def serve(box: Box, port: int) -> None:
    token = os.environ.get("WORLDVIZ_INBOX_TOKEN", "")
    if token and len(token) < 16:
        raise SystemExit("WORLDVIZ_INBOX_TOKEN must be at least 16 characters.")
    shared = os.environ.get("WORLDVIZ_INBOX_KEY", "")
    if shared and len(shared) < 16:
        raise SystemExit("WORLDVIZ_INBOX_KEY must be at least 16 characters.")
    print(f"Inbox on 127.0.0.1:{port}. The owner's page is {'on' if token else 'off, because WORLDVIZ_INBOX_TOKEN is not set'}.")
    ThreadingHTTPServer(("127.0.0.1", port), handler(box, token, os.environ.get("WORLDVIZ_PROXY") == "1", shared)).serve_forever()
