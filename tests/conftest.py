"""A fake Mastodon server, and a browser page with the viewer opened from disk."""
import base64
import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import pytest
from playwright.sync_api import sync_playwright

INDEX = (Path(__file__).parent.parent / "index.html").as_uri()
SVG = '<svg xmlns="http://www.w3.org/2000/svg" width="300" height="200"><rect width="300" height="200" fill="teal"/></svg>'
CORS = {"access-control-allow-origin": "*", "access-control-expose-headers": "X-RateLimit-Reset"}
RESET = "2030-01-01T12:00:00.000Z"


def names(post):
    return {t["name"].lower() for t in post["tags"]}


class FakeServer:
    def __init__(self):
        self.posts, self.requests = [], []
        self.fail = {}  # part of a URL -> HTTP status, "abort" or "html"
        self.accounts = {}  # full lower-case name -> account
        self._held, self._waiting = None, []

    def add(self, tags=("lichen",), acct="ana@example.com", text="<p>hi</p>", media=1, kind="image",
            description="", **overrides):
        """Add a post older than all earlier ones."""
        n = len(self.posts) + 1
        full = (acct if "@" in acct else acct + "@mastodon.social").lower()
        account = self.accounts.setdefault(full, {"id": str(len(self.accounts) + 1), "acct": acct, "url": f"https://example.com/@{acct}"})
        post = {
            "id": str(10**17 - n),
            "uri": f"https://example.com/posts/{n}",
            "url": f"https://example.com/@x/{n}",
            "created_at": (datetime(2026, 12, 1, tzinfo=timezone.utc) - timedelta(minutes=n)).isoformat(),
            "account": account, "content": text, "spoiler_text": "", "sensitive": False, "reblog": None,
            "tags": [{"name": t} for t in tags],
            "media_attachments": [
                {"id": f"{n}-{i}", "type": k, "description": description, "meta": {},
                 "url": f"https://media.test/{n}-{i}.{'svg' if k == 'image' else 'webm'}",
                 "preview_url": f"https://media.test/{n}-{i}.svg"}
                for i, k in enumerate([kind] * media if isinstance(kind, str) else kind)],
            **overrides,
        }
        self.posts.append(post)
        return post

    def hold(self, part):
        """Leave matching requests unanswered until release()."""
        self._held = part

    def release(self):
        self._held, waiting, self._waiting = None, self._waiting, []
        for route in waiting:
            self._answer(route)

    def handle(self, route):
        url = unquote(route.request.url)
        self.requests.append(url)
        if self._held and self._held in url:
            self._waiting.append(route)
        else:
            self._answer(route)

    def _answer(self, route):
        url = unquote(route.request.url)
        how = next((how for part, how in self.fail.items() if part in url), None)
        if how == "abort":
            return route.abort()
        if how == "html":
            return route.fulfill(status=200, headers=CORS, content_type="text/html", body="<h1>Hello</h1>")
        status, body = (how, {"error": "no"}) if how else self._body(url)
        route.fulfill(status=status, headers={**CORS, "x-ratelimit-reset": RESET},
                      content_type="application/json", body=json.dumps(body))

    def _body(self, url):
        parts = urlparse(url)
        query, path = parse_qs(parts.query), parts.path.split("/api/v1/")[1].split("/")
        if path[:2] == ["accounts", "lookup"]:
            acct = query["acct"][0].lower()
            found = self.accounts.get(acct if "@" in acct else acct + "@" + parts.netloc)
            return (200, found) if found else (404, {"error": "Record not found"})
        if path[:2] == ["timelines", "tag"]:
            wanted = {path[2].lower(), *(t.lower() for t in query.get("any[]", [])[:4])}
            required = {t.lower() for t in query.get("all[]", [])[:4]}
            posts = [p for p in self.posts if wanted & names(p) and required <= names(p)]
        elif path[0] == "accounts" and path[2] == "statuses":
            posts = [p for p in self.posts if p["account"]["id"] == path[1]]
            if "tagged" in query:
                posts = [p for p in posts if query["tagged"][0].lower() in names(p)]
        else:
            return 404, {"error": "Record not found"}
        if "max_id" in query:
            posts = [p for p in posts if p["id"] < query["max_id"][0]]  # ids all have the same length
        return 200, posts[:min(40, int(query.get("limit", ["20"])[0]))]


@pytest.fixture
def server():
    return FakeServer()


@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=shutil.which("chromium"))
        yield browser
        browser.close()


@pytest.fixture(scope="session")
def clip(browser):
    """A few seconds of real, playable video with sound, recorded from a canvas and a tone."""
    page = browser.new_page()
    page.mouse.click(5, 5)  # browsers only allow sound after a click
    data = page.evaluate("""async () => {
        const canvas = document.createElement('canvas'), draw = canvas.getContext('2d'), chunks = [];
        const audio = new AudioContext(), tone = audio.createOscillator(), sound = audio.createMediaStreamDestination();
        tone.connect(sound);
        tone.start();
        await audio.resume();
        const stream = new MediaStream([...canvas.captureStream(20).getTracks(), ...sound.stream.getTracks()]);
        const recorder = new MediaRecorder(stream, { mimeType: 'video/webm' });
        recorder.ondataavailable = e => chunks.push(e.data);
        const timer = setInterval(() => { draw.fillStyle = `hsl(${performance.now() / 5} 80% 50%)`; draw.fillRect(0, 0, 300, 150); }, 40);
        recorder.start();
        await new Promise(r => setTimeout(r, 4000));
        await new Promise(r => { recorder.onstop = r; recorder.stop(); });
        clearInterval(timer);
        return btoa(String.fromCharCode(...new Uint8Array(await new Blob(chunks).arrayBuffer())));
    }""")
    page.close()
    return base64.b64decode(data)


@pytest.fixture
def app(browser, server, clip):
    context = browser.new_context(viewport={"width": 1200, "height": 800})
    context.set_default_timeout(5000)
    context.route("https://**", lambda route: route.abort())
    context.route("https://media.test/**", lambda route: route.fulfill(content_type="image/svg+xml", body=SVG))
    context.route("https://media.test/*.webm", lambda route: route.fulfill(content_type="video/webm", body=clip))
    context.route("https://*/api/v1/**", server.handle)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(INDEX)
    yield page
    context.close()
    assert errors == []
