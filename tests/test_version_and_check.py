from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import tempfile
import threading
import unittest

import config
from core.version import expected_asset_name, is_newer_version, parse_semver
from services import update_service
from services.update_logger import close_update_logger


class VersionTests(unittest.TestCase):
    def test_semver_ordering_and_prereleases(self):
        self.assertTrue(is_newer_version("v0.3.0", "0.2.0"))
        self.assertTrue(is_newer_version("0.3.0", "0.3.0-rc.1"))
        self.assertFalse(is_newer_version("v0.2.0", "0.2.0"))
        self.assertFalse(is_newer_version("v0.1.9", "0.2.0"))
        self.assertFalse(is_newer_version("v0.3.0-beta.1", "0.2.0", allow_prerelease=False))
        self.assertTrue(is_newer_version("v0.3.0-beta.1", "0.2.0", allow_prerelease=True))
        self.assertTrue(is_newer_version("v0.2.0", "0.0.0-dev"))
        self.assertFalse(is_newer_version("not-a-version", "0.2.0"))
        self.assertEqual(str(parse_semver("v1.2.3+build9")), "1.2.3")

    def test_resolve_data_dir_layout(self):
        base = Path("/home/admin/Kiosko/releases/v0.3.0")
        self.assertEqual(config.resolve_data_dir(base, frozen=True), Path("/home/admin/Kiosko"))
        flat = Path("/home/admin/Descargas/Kiosko-v0.2.0-linux-arm64")
        self.assertEqual(config.resolve_data_dir(flat, frozen=True), flat)
        self.assertEqual(config.resolve_data_dir(base, frozen=False), base)


class _FakeServer:
    def __init__(self):
        self.routes: dict[str, tuple[int, dict, bytes]] = {}
        self.last_headers: dict[str, str] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                outer.last_headers = {k.lower(): v for k, v in self.headers.items()}
                if self.path not in outer.routes:
                    self.send_response(404)
                    self.end_headers()
                    return
                status, headers, body = outer.routes[self.path]
                if status == 200 and headers.get("ETag") and self.headers.get("If-None-Match") == headers["ETag"]:
                    self.send_response(304)
                    self.end_headers()
                    return
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.base_url = f"http://127.0.0.1:{self.port}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class UpdateCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.server = _FakeServer()
        self._orig = (
            config.DATA_DIR,
            config.LOGS_DIR,
            config.APP_VERSION,
            config.AUTO_UPDATE_ENABLED,
            config.AUTO_UPDATE_PRERELEASE,
            config.AUTO_UPDATE_REPO,
            config.AUTO_UPDATE_API_BASE,
        )
        config.DATA_DIR = self.tmp_path
        config.LOGS_DIR = self.tmp_path / "logs"
        config.APP_VERSION = "0.2.0"
        config.AUTO_UPDATE_ENABLED = True
        config.AUTO_UPDATE_PRERELEASE = False
        config.AUTO_UPDATE_REPO = "Santromix03/Kiosko-App"
        config.AUTO_UPDATE_API_BASE = self.server.base_url

    def tearDown(self):
        close_update_logger()
        (
            config.DATA_DIR,
            config.LOGS_DIR,
            config.APP_VERSION,
            config.AUTO_UPDATE_ENABLED,
            config.AUTO_UPDATE_PRERELEASE,
            config.AUTO_UPDATE_REPO,
            config.AUTO_UPDATE_API_BASE,
        ) = self._orig
        self.server.close()
        self.tmp.cleanup()

    def _release_json(self, tag: str, target: str = "linux-arm64", prerelease: bool = False):
        asset_name = expected_asset_name(tag, target)
        return {
            "tag_name": tag,
            "draft": False,
            "prerelease": prerelease,
            "published_at": "2026-12-13T00:00:00Z",
            "assets": [
                {
                    "name": asset_name,
                    "browser_download_url": f"{self.server.base_url}/dl/{asset_name}",
                    "size": 12345,
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": f"{self.server.base_url}/dl/SHA256SUMS.txt",
                    "size": 128,
                },
            ],
        }

    def test_detects_newer_release_and_uses_etag(self):
        body = json.dumps(self._release_json("v0.3.0", "linux-arm64")).encode()
        self.server.routes["/repos/Santromix03/Kiosko-App/releases/latest"] = (
            200,
            {"Content-Type": "application/json", "ETag": '"abc123"'},
            body,
        )

        res1 = update_service.check_for_update(target="linux-arm64")
        self.assertEqual(res1.status, "update_available")
        self.assertFalse(res1.from_cache)
        self.assertEqual(res1.release.tag_name, "v0.3.0")

        res2 = update_service.check_for_update(target="linux-arm64")
        self.assertEqual(res2.status, "update_available")
        self.assertTrue(res2.from_cache)
        self.assertEqual(self.server.last_headers.get("if-none-match"), '"abc123"')

    def test_ignores_same_or_older_version(self):
        body = json.dumps(self._release_json("v0.2.0", "linux-arm64")).encode()
        self.server.routes["/repos/Santromix03/Kiosko-App/releases/latest"] = (
            200,
            {"Content-Type": "application/json"},
            body,
        )
        res = update_service.check_for_update(target="linux-arm64")
        self.assertEqual(res.status, "up_to_date")

    def test_prerelease_handling(self):
        releases = [
            self._release_json("v0.4.0-rc.1", "linux-arm64", prerelease=True),
            self._release_json("v0.2.0", "linux-arm64", prerelease=False),
        ]
        self.server.routes["/repos/Santromix03/Kiosko-App/releases?per_page=10"] = (
            200,
            {"Content-Type": "application/json"},
            json.dumps(releases).encode(),
        )
        config.AUTO_UPDATE_PRERELEASE = True
        res = update_service.check_for_update(target="linux-arm64")
        self.assertEqual(res.status, "update_available")
        self.assertEqual(res.release.tag_name, "v0.4.0-rc.1")

    def test_handles_rate_limit_and_malformed_and_offline(self):
        self.server.routes["/repos/Santromix03/Kiosko-App/releases/latest"] = (
            403,
            {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1700000000"},
            b"{}",
        )
        res = update_service.check_for_update(target="linux-arm64")
        self.assertEqual(res.status, "rate_limited")

        self.server.routes["/repos/Santromix03/Kiosko-App/releases/latest"] = (
            200,
            {"Content-Type": "application/json"},
            b"not-json{{{",
        )
        res_bad = update_service.check_for_update(target="linux-arm64")
        self.assertEqual(res_bad.status, "error")

        res_offline = update_service.check_for_update(
            api_base="http://127.0.0.1:9", target="linux-arm64"
        )
        self.assertEqual(res_offline.status, "error")

    def test_skips_failed_version(self):
        update_service.save_update_state({"failed_versions": ["0.3.0"]})
        body = json.dumps(self._release_json("v0.3.0", "linux-arm64")).encode()
        self.server.routes["/repos/Santromix03/Kiosko-App/releases/latest"] = (
            200,
            {"Content-Type": "application/json"},
            body,
        )
        res = update_service.check_for_update(target="linux-arm64")
        self.assertEqual(res.status, "skipped_failed")


if __name__ == "__main__":
    unittest.main()
