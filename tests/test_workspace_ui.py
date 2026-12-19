"""Static contract for the shipped, same-origin v3 entry point. No browser required."""

import re
from html.parser import HTMLParser
from pathlib import Path

PUBLIC = Path(__file__).resolve().parents[1] / "frontend"


class Page(HTMLParser):
    def __init__(self):
        super().__init__()
        self.ids = set()
        self.references = set()
        self.assets = set()
        self.feed((PUBLIC / "index.html").read_text())

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        assert not any(key.startswith("on") or key == "style" for key in attrs)
        assert tag not in ("iframe", "style", "object", "base")
        if tag == "script":
            assert attrs.get("src") and attrs.get("type") == "module"
        if "id" in attrs:
            assert attrs["id"] not in self.ids
            self.ids.add(attrs["id"])
        for key in ("for", "aria-labelledby", "aria-describedby", "aria-controls"):
            self.references.update(attrs.get(key, "").split())
        for key in ("src", "href"):
            if key not in attrs:
                continue
            if attrs[key].startswith("#"):
                self.references.add(attrs[key][1:])
            else:
                assert re.fullmatch(r"/static/[\w-]+\.(?:js|css|svg)", attrs[key])
                self.assets.add(attrs[key].split("/")[-1])


def test_workspace_entry_point_is_local():
    page = Page()
    assert {"workspace.js", "workspace.css"} <= page.assets
    assert not page.references - page.ids
    for name in page.assets:
        assert (PUBLIC / name).is_file()
    assert {"chatForm", "messageInput", "sources", "knowledge", "models", "sendButton"} <= page.ids


def test_workspace_has_one_http_boundary_and_no_html_sinks():
    modules = {p.name: p.read_text() for p in PUBLIC.glob("*.js") if p.name != "script.js"}
    code = "\n".join(modules.values())
    assert code.count("fetch(") == 1
    assert "/api/v3/" in code
    assert 'referrerPolicy: "same-origin"' in code and 'mode: "same-origin"' in code
    for name in re.findall(r'from "\./([-\w]+\.js)"', code):
        assert name in modules
    for unsafe in (
        "innerHTML",
        "outerHTML",
        "insertAdjacentHTML",
        "eval(",
        "localStorage",
        "sessionStorage",
        "document.write(",
        "sendBeacon",
        "XMLHttpRequest",
        "new WebSocket",
    ):
        assert unsafe not in code
    css = (PUBLIC / "workspace.css").read_text()
    assert "@import" not in css and "url(" not in css
    assert "prefers-reduced-motion" in css
