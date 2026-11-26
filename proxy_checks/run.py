"""Exercise the shipped policy through real NGINX and a disposable local upstream."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from urllib.parse import parse_qs, urlsplit


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "security" / "nginx" / "local.conf"


class MockUpstream(ThreadingHTTPServer):
    """Records only synthetic requests; never imports or connects to the app."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), MockHandler)
        self.records: list[dict] = []
        self.records_lock = threading.Lock()
        self.frontend = None

    def record(self, value: dict) -> None:
        with self.records_lock:
            self.records.append(value)

    def snapshot(self) -> list[dict]:
        with self.records_lock:
            return list(self.records)


class MockHandler(BaseHTTPRequestHandler):
    server: MockUpstream
    protocol_version = "HTTP/1.1"

    def log_message(self, _format: str, *args: object) -> None:
        pass

    def handle_request(self) -> None:
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        record = {
            "method": self.command,
            "path": self.path,
            "headers": {key.lower(): value for key, value in self.headers.items()},
        }
        self.server.record(record)
        if self.server.frontend is not None:
            status, headers, payload = self.server.frontend.respond(self.command, self.path, body)
            self.send_response(status)
            for key, value in headers.items():
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(payload)
            return
        path = urlsplit(self.path).path
        status = 200
        location = None
        if self.command == "POST" and path == "/section/0":
            action = parse_qs(body.decode("ascii")).get("action", [""])[0]
            if action in {"save", "submit"}:
                status, location = 302, f"/{action}"

        payload = json.dumps(record).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        if location:
            self.send_header("Location", location)
        # Deliberately permissive mock headers prove that the boundary overrides them.
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Credentials", "true")
        self.send_header("Cache-Control", "public, max-age=3600")
        self.send_header("Set-Cookie", "session=synthetic; Path=/")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(payload)

    do_GET = handle_request
    do_HEAD = handle_request
    do_POST = handle_request
    do_PUT = handle_request
    do_PATCH = handle_request
    do_DELETE = handle_request
    do_OPTIONS = handle_request
    do_TRACE = handle_request


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


class ProxyFixture:
    def __init__(self, nginx: str, source: str) -> None:
        self.nginx = nginx
        self.source = source
        self.port = free_port()
        self.origin = f"http://localhost:{self.port}"
        self.host = f"localhost:{self.port}"
        self.upstream = MockUpstream()
        self.process: subprocess.Popen | None = None
        self.thread: threading.Thread | None = None

    def request(
        self,
        method: str,
        path: str,
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        *,
        direct: bool = False,
    ) -> tuple[int, dict[str, str], bytes]:
        request_headers = {"Host": self.host, **(headers or {})}
        port = self.upstream.server_port if direct else self.port
        connection = HTTPConnection("127.0.0.1", port, timeout=3)
        try:
            connection.request(method, path, body=body, headers=request_headers)
            response = connection.getresponse()
            return response.status, dict(response.getheaders()), response.read()
        finally:
            connection.close()

    @contextmanager
    def running(self):
        with tempfile.TemporaryDirectory(prefix="safeguard-proxy-") as directory:
            prefix = Path(directory)
            for child in ("logs", "temp/client_body", "temp/proxy"):
                (prefix / child).mkdir(parents=True, exist_ok=True)
            # Replace only deployment ports, leaving every policy rule intact.
            rendered = self.source.replace(":8080", f":{self.port}")
            rendered = rendered.replace("X-Forwarded-Port 8080;", f"X-Forwarded-Port {self.port};")
            rendered = rendered.replace("127.0.0.1:5000", f"127.0.0.1:{self.upstream.server_port}")
            config = prefix / "nginx.conf"
            config.write_text(rendered, encoding="utf-8")
            self.rendered_sha256 = hashlib.sha256(rendered.encode()).hexdigest()
            command = [self.nginx, "-p", prefix.as_posix() + "/", "-c", config.as_posix()]
            check = subprocess.run(command + ["-t"], capture_output=True, text=True, timeout=10)
            if check.returncode:
                self.upstream.server_close()
                raise RuntimeError(f"nginx -t failed:\n{check.stdout}{check.stderr}")
            self.thread = threading.Thread(target=self.upstream.serve_forever, daemon=True)
            self.thread.start()
            try:
                with (prefix / "process.log").open("w+", encoding="utf-8") as output:
                    # One foreground process gives deterministic teardown on Linux/Windows.
                    self.process = subprocess.Popen(
                        command + ["-g", "daemon off; master_process off;"],
                        stdout=output,
                        stderr=output,
                    )
                    deadline = time.monotonic() + 5
                    while True:
                        if self.process.poll() is not None:
                            output.seek(0)
                            raise RuntimeError(f"NGINX exited during startup:\n{output.read()}")
                        try:
                            if self.request("GET", "/")[0] == 200:
                                break
                        except OSError:
                            pass
                        if time.monotonic() >= deadline:
                            raise RuntimeError("NGINX did not become ready within 5 seconds")
                        time.sleep(0.05)
                    yield self
            finally:
                if self.process is not None and self.process.poll() is None:
                    self.process.terminate()
                    try:
                        self.process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        self.process.kill()
                        self.process.wait(timeout=5)
                self.upstream.shutdown()
                self.upstream.server_close()
                if self.thread is not None:
                    self.thread.join(timeout=2)


class ProxyPolicyTests(unittest.TestCase):
    fixture: ProxyFixture

    def trusted(self) -> dict[str, str]:
        return {"Origin": self.fixture.origin, "Sec-Fetch-Site": "same-origin"}

    def assert_blocked(self, method: str, path: str, headers: dict[str, str], status: int = 403) -> None:
        before = len(self.fixture.upstream.snapshot())
        actual, _, _ = self.fixture.request(method, path, headers)
        self.assertEqual(status, actual)
        self.assertEqual(before, len(self.fixture.upstream.snapshot()), "Rejected request reached upstream")

    def test_same_origin_form_and_scan_requests(self) -> None:
        for method, path in (("POST", "/submit"), ("POST", "/section/0"), ("GET", "/firewallantivirus"), ("GET", "/update"), ("GET", "/access")):
            with self.subTest(method=method, path=path):
                status, _, payload = self.fixture.request(method, path, self.trusted())
                self.assertEqual(200, status)
                self.assertEqual(method, json.loads(payload)["method"])

    def test_initial_navigation_and_assets_work_without_source_headers(self) -> None:
        for path in ("/", "/scan", "/results", "/report", "/static/css/report.css", "/static/js/script.js"):
            with self.subTest(path=path):
                self.assertEqual(200, self.fixture.request("GET", path)[0])

    def test_section_redirect_preserves_save_and_submit(self) -> None:
        for action in ("save", "submit"):
            with self.subTest(action=action):
                status, headers, _ = self.fixture.request(
                    "POST", "/section/0", self.trusted(), f"action={action}".encode()
                )
                self.assertEqual(302, status)
                self.assertEqual(f"/{action}", headers["Location"])
                # A same-origin form redirect GET generally has Referer, not Origin.
                following = {"Referer": self.fixture.origin + "/section/0", "Sec-Fetch-Site": "same-origin"}
                self.assertEqual(200, self.fixture.request("GET", headers["Location"], following)[0])

    def test_absent_metadata_still_accepts_exact_origin_or_referer(self) -> None:
        for source in ({"Origin": self.fixture.origin}, {"Referer": self.fixture.origin + "/section/0"}):
            for method, path in (("POST", "/section/0"), ("GET", "/start"), ("GET", "/save"), ("HEAD", "/submit")):
                with self.subTest(source=source, method=method, path=path):
                    self.assertEqual(200, self.fixture.request(method, path, source)[0])

    def test_foreign_null_and_lookalike_origins_are_blocked(self) -> None:
        for origin in ("https://attacker.invalid", "null", self.fixture.origin + ".attacker.invalid", self.fixture.origin + "@attacker.invalid", "http://localhost:1", self.fixture.origin + "/"):
            with self.subTest(origin=origin):
                self.assert_blocked("POST", "/section/0", {"Origin": origin})

    def test_untrusted_origin_cannot_use_trusted_referer_fallback(self) -> None:
        for origin in ("null", "https://attacker.invalid"):
            with self.subTest(origin=origin):
                self.assert_blocked("POST", "/submit", {"Origin": origin, "Referer": self.fixture.origin + "/"})

    def test_foreign_and_lookalike_referers_are_blocked(self) -> None:
        for referer in ("https://attacker.invalid/", self.fixture.origin + ".attacker.invalid/", self.fixture.origin + "@attacker.invalid/", "http://localhost:1/", self.fixture.origin):
            with self.subTest(referer=referer):
                self.assert_blocked("GET", "/save", {"Referer": referer})

    def test_metadata_does_not_replace_source_validation(self) -> None:
        self.assert_blocked("POST", "/section/0", {"Sec-Fetch-Site": "same-origin"})
        self.assert_blocked("GET", "/submit", {"Sec-Fetch-Site": "same-origin"})

    def test_cross_site_and_same_site_metadata_are_rejected(self) -> None:
        sensitive = [("POST", "/section/0")]
        for path in ("/start", "/save", "/submit", "/firewallantivirus", "/update", "/access"):
            sensitive.extend((("GET", path), ("HEAD", path)))
        for metadata in ("cross-site", "same-site", "none", "unrecognized"):
            for method, path in sensitive:
                with self.subTest(metadata=metadata, method=method, path=path):
                    self.assert_blocked(method, path, {"Origin": self.fixture.origin, "Sec-Fetch-Site": metadata})

    def test_unsafe_methods_without_source_are_blocked(self) -> None:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                self.assert_blocked(method, "/section/0", {})

    def test_sensitive_get_and_head_paths_fail_closed_without_source(self) -> None:
        paths = (
            "/start", "/start/", "/%73tart", "/save", "/submit", "/save/", "/submit/",
            "/save?assessment=synthetic", "/%73ave", "/%73ubmit", "//save", "/section/../submit",
            "/firewallantivirus", "/firewallantivirus/", "/update", "/update/", "/access", "/access/",
            "/%75pdate", "/access?synthetic=true",
        )
        for path in paths:
            for method in ("GET", "HEAD"):
                with self.subTest(path=path, method=method):
                    self.assert_blocked(method, path, {})

    def test_device_work_get_and_head_reject_untrusted_origin_or_referer(self) -> None:
        for path in ("/firewallantivirus", "/update", "/access"):
            for method in ("GET", "HEAD"):
                for source in ({"Origin": "http://localhost:1"}, {"Referer": "https://attacker.invalid/"}):
                    with self.subTest(path=path, method=method, source=source):
                        self.assert_blocked(method, path, source)

    def test_wrong_hosts_are_rejected_even_with_trusted_source(self) -> None:
        for host in ("attacker.invalid", "localhost", "localhost:1", self.fixture.host + ".attacker.invalid", f"127.0.0.1:{self.fixture.port}"):
            with self.subTest(host=host):
                self.assert_blocked("POST", "/submit", {**self.trusted(), "Host": host}, status=421)

    def test_security_headers_are_on_success_and_rejections(self) -> None:
        requests = (("GET", "/", {}), ("GET", "/save", {}), ("GET", "/", {"Host": "attacker.invalid"}))
        for method, path, request_headers in requests:
            with self.subTest(path=path, headers=request_headers):
                _, headers, _ = self.fixture.request(method, path, request_headers)
                policy = {part.strip() for part in headers["Content-Security-Policy"].split(";")}
                for directive in ("default-src 'none'", "script-src 'self'", "style-src 'self'", "connect-src 'self'", "form-action 'self'", "frame-ancestors 'none'", "base-uri 'none'"):
                    self.assertIn(directive, policy)
                self.assertNotIn("'unsafe-inline'", headers["Content-Security-Policy"])
                self.assertNotIn("'unsafe-eval'", headers["Content-Security-Policy"])
                self.assertEqual("DENY", headers["X-Frame-Options"])
                self.assertEqual("nosniff", headers["X-Content-Type-Options"])
                self.assertEqual("strict-origin-when-cross-origin", headers["Referrer-Policy"])
                self.assertIn("camera=()", headers["Permissions-Policy"])
                self.assertEqual("no-store", headers["Cache-Control"])

    def test_upstream_cors_permissions_are_removed(self) -> None:
        _, headers, _ = self.fixture.request("GET", "/")
        self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertNotIn("Access-Control-Allow-Credentials", headers)

    def test_session_cookie_has_local_browser_flags(self) -> None:
        _, headers, _ = self.fixture.request("GET", "/")
        flags = {part.strip().lower() for part in headers["Set-Cookie"].split(";")}
        self.assertIn("httponly", flags)
        self.assertIn("samesite=strict", flags)
        self.assertNotIn("secure", flags, "Local HTTP config must not pretend to provide TLS")

    def test_client_forwarding_headers_are_replaced(self) -> None:
        forged = {
            "X-Forwarded-Host": "attacker.invalid",
            "X-Forwarded-Proto": "https",
            "X-Forwarded-For": "203.0.113.99",
            "X-Forwarded-Port": "443",
            "X-Real-IP": "203.0.113.99",
            "Forwarded": "for=203.0.113.99;host=attacker.invalid",
        }
        status, _, payload = self.fixture.request("GET", "/", forged)
        self.assertEqual(200, status)
        received = json.loads(payload)["headers"]
        self.assertEqual(self.fixture.host, received["host"])
        self.assertEqual(self.fixture.host, received["x-forwarded-host"])
        self.assertEqual("http", received["x-forwarded-proto"])
        self.assertEqual(str(self.fixture.port), received["x-forwarded-port"])
        self.assertEqual("127.0.0.1", received["x-forwarded-for"])
        self.assertEqual("127.0.0.1", received["x-real-ip"])
        self.assertNotIn("forwarded", received)

    def test_oversized_form_is_rejected_before_upstream(self) -> None:
        before = len(self.fixture.upstream.snapshot())
        status, _, _ = self.fixture.request("POST", "/section/0", self.trusted(), b"x" * (64 * 1024 + 1))
        self.assertEqual(413, status)
        self.assertEqual(before, len(self.fixture.upstream.snapshot()))

    def test_direct_upstream_access_demonstrates_documented_bypass(self) -> None:
        self.assert_blocked("GET", "/save", {})
        before = len(self.fixture.upstream.snapshot())
        self.assertEqual(200, self.fixture.request("GET", "/save", direct=True)[0])
        self.assertEqual(before + 1, len(self.fixture.upstream.snapshot()))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--nginx", default=shutil.which("nginx"), help="Path to an installed real NGINX binary")
    parser.add_argument("--report", type=Path, help="Write machine-readable verification evidence")
    parser.add_argument("--browser", action="store_true", help="Also run Chromium against the actual proxy policy")
    parser.add_argument("--rendered", type=Path, help="Existing frontend renderer output, required with --browser")
    parser.add_argument("--browser-report", type=Path, help="Chromium evidence file, required with --browser")
    arguments = parser.parse_args()
    if arguments.browser and (arguments.rendered is None or arguments.browser_report is None):
        parser.error("--browser requires --rendered and --browser-report")
    source = CONFIG.read_text(encoding="utf-8")
    report = {
        "config": "security/nginx/local.conf",
        "source_sha256": hashlib.sha256(source.encode()).hexdigest(),
        "scope": "real NGINX against a disposable local mock; no Flask/database/Windows checks",
        "status": "unverified",
        "tests_run": 0,
    }
    if arguments.browser:
        report["browser_status"] = "not_run"
    exit_code = 2
    try:
        if not arguments.nginx:
            raise RuntimeError("NGINX is not installed. Install the official package or run the proxy-security-checks CI job; this is not a pass.")
        version = subprocess.run([arguments.nginx, "-v"], capture_output=True, text=True, timeout=5)
        if version.returncode:
            raise RuntimeError("The supplied NGINX binary did not return its version successfully")
        report["nginx_version"] = (version.stderr + version.stdout).strip()
        with ProxyFixture(arguments.nginx, source).running() as fixture:
            report["rendered_sha256"] = fixture.rendered_sha256
            ProxyPolicyTests.fixture = fixture
            result = unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(ProxyPolicyTests))
            report.update(
                status="passed" if result.wasSuccessful() else "failed",
                tests_run=result.testsRun,
                failures=[{"test": str(test), "detail": detail} for test, detail in result.failures],
                errors=[{"test": str(test), "detail": detail} for test, detail in result.errors],
                skipped=[{"test": str(test), "reason": reason} for test, reason in result.skipped],
            )
            exit_code = 0 if result.wasSuccessful() else 1
            if arguments.browser and result.wasSuccessful():
                from fixtures import FrontendFixtures
                other_origin = f"http://127.0.0.1:{fixture.upstream.server_port}"
                fixture.upstream.frontend = FrontendFixtures(arguments.rendered, fixture.origin, other_origin)
                arguments.browser_report.parent.mkdir(parents=True, exist_ok=True)
                browser = subprocess.run(
                    ["node", str(ROOT / "proxy_checks/browser_policy.cjs"), fixture.origin, other_origin, str(arguments.browser_report)],
                    timeout=100,
                )
                report["browser_status"] = "passed" if browser.returncode == 0 else "failed"
                if browser.returncode:
                    report["status"] = "failed"
                    exit_code = 1
    except Exception as error:
        # The CLI boundary records setup/browser failures as evidence, never green.
        exit_code = 2
        if report["tests_run"]:
            report["status"] = "failed"
        report["reason"] = str(error)
        print(str(error), file=sys.stderr)
    finally:
        if arguments.report:
            arguments.report.parent.mkdir(parents=True, exist_ok=True)
            arguments.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
