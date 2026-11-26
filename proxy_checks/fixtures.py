"""Disposable browser responses derived from the existing frontend renderer."""

from html import escape
import importlib.util
import json
import mimetypes
from pathlib import Path
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[1]


class FrontendFixtures:
    def __init__(self, rendered: Path, origin: str, other_origin: str) -> None:
        self.rendered = rendered.resolve()
        self.origin = origin
        self.other_origin = other_origin
        self.scan_response = b"SYNTHETIC RESPONSE: no Windows check was performed."
        self.submissions: list[dict] = []
        self.external_hits = {"script": 0, "form": 0}
        self.pages = {
            "/": "step1", "/scan": "step2", "/results": "step4",
            "/report": "step5", "/save": "exit", "/notmet": "notmet", "/partly": "partly",
            "/section/0": "step3-first", "/section/1": "step3", "/section/3": "step3-last",
        }
        for name in self.pages.values():
            if not (self.rendered / "runtime" / f"{name}.html").is_file():
                raise ValueError(f"Missing rendered runtime fixture: {name}")

        # Existing fixtures include questions 0, 1 and 3. Render question 2 with
        # that same renderer's inputs and real template to complete the native flow.
        spec = importlib.util.spec_from_file_location("proxy_frontend_renderer", ROOT / "frontend_checks/render_fixtures.py")
        renderer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(renderer)
        environment = renderer.Environment(
            loader=renderer.FileSystemLoader(ROOT / "flask-test/templates"),
            undefined=renderer.StrictUndefined,
            autoescape=renderer.select_autoescape(["html"]),
        )
        environment.globals.update(url_for=renderer.url_for, get_flashed_messages=lambda **kwargs: [])
        self.question_two = environment.get_template("step3.html").render(**renderer.question(step=2), preview=False).encode()

    @staticmethod
    def redirect(path: str) -> tuple[int, dict, bytes]:
        return 302, {"Location": path}, b""

    def respond(self, method: str, request_path: str, body: bytes) -> tuple[int, dict, bytes]:
        path = urlsplit(request_path).path
        html_headers = {"Content-Type": "text/html; charset=utf-8"}
        if path == "/_proxy-checks/external.js":
            self.external_hits["script"] += 1
            return 200, {"Content-Type": "application/javascript"}, b"window.externalPolicyProbeExecuted = true;"
        if path == "/_proxy-checks/external-submit":
            self.external_hits["form"] += 1
            return 200, html_headers, b"<p>Controlled external form target</p>"
        if path == "/_proxy-checks/negative":
            other = escape(self.other_origin, quote=True)
            page = f'''<!doctype html><title>Controlled CSP negative cases</title>
<script src="{other}/_proxy-checks/external.js"></script>
<form id="external-form" action="{other}/_proxy-checks/external-submit" method="post">
<button type="submit">Submit external test form</button></form>'''
            return 200, html_headers, page.encode()
        if path == "/_proxy-checks/frame-parent":
            target = escape(self.origin + "/report", quote=True)
            page = f'<!doctype html><title>Controlled frame parent</title><iframe id="protected-frame" src="{target}"></iframe>'
            return 200, html_headers, page.encode()
        if path == "/_proxy-checks/submissions":
            return 200, {"Content-Type": "application/json"}, json.dumps(self.submissions).encode()
        if path == "/_proxy-checks/probe-hits":
            return 200, {"Content-Type": "application/json"}, json.dumps(self.external_hits).encode()
        if method == "POST":
            values = parse_qs(body.decode("utf-8"))
            self.submissions.append({"path": path, "values": values})
            if path == "/submit":
                return self.redirect("/scan")
            if path.startswith("/section/"):
                step = int(path.rsplit("/", 1)[1])
                action = values.get("action", [""])[0]
                if action in {"save", "submit"}:
                    return self.redirect(f"/{action}")
                if action in {"next", "back"}:
                    destination = step + (1 if action == "next" else -1)
                    return self.redirect(f"/section/{destination}")
        if path == "/start":
            return self.redirect("/section/0")
        if path == "/submit":
            return self.redirect("/results")
        if path in {"/firewallantivirus", "/update", "/access"}:
            return 200, {"Content-Type": "text/plain; charset=utf-8"}, self.scan_response
        if path == "/section/2":
            return 200, html_headers, self.question_two
        if path in self.pages:
            return 200, html_headers, (self.rendered / "runtime" / f"{self.pages[path]}.html").read_bytes()
        if path.startswith("/static/"):
            asset = (self.rendered / path.lstrip("/")).resolve()
            if asset.is_relative_to(self.rendered / "static") and asset.is_file():
                content_type = mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
                return 200, {"Content-Type": content_type}, asset.read_bytes()
        return 404, {"Content-Type": "text/plain"}, b"Unknown disposable fixture route"
