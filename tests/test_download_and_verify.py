import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import tarfile
import tempfile
import threading
import unittest
import zipfile

import config
from core.version import expected_asset_name
from services import update_service
from services.update_logger import close_update_logger


def _make_zip_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for name, data in entries.items():
            zf.writestr(name, data)
    return buf.getvalue()


def _make_targz_bytes(entries: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, data in entries.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(data)
            info.mode = 0o755 if name.endswith("/Kiosko") or name == "Kiosko" else 0o644
            tf.addfile(info, io.BytesIO(data))
    return buf.getvalue()


class _AssetServer:
    def __init__(self):
        self.routes: dict[str, list[tuple[int, dict, bytes]]] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                queue = outer.routes.get(self.path)
                if not queue:
                    self.send_response(404)
                    self.end_headers()
                    return
                status, headers, body = queue[0] if len(queue) == 1 else queue.pop(0)
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format, *args):
                return

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base_url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def set_route(self, path: str, status: int, body: bytes, headers: dict | None = None):
        self.routes[path] = [(status, headers or {}, body)]

    def set_sequence(self, path: str, responses: list[tuple[int, dict, bytes]]):
        self.routes[path] = list(responses)

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class DownloadAndVerifyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self.tmp.name)
        self.server = _AssetServer()
        self._orig = (
            config.DATA_DIR,
            config.LOGS_DIR,
            config.STAGING_DIR,
            config.APP_VERSION,
            config.AUTO_UPDATE_REPO,
            config.AUTO_UPDATE_API_BASE,
        )
        config.DATA_DIR = self.tmp_path
        config.LOGS_DIR = self.tmp_path / "logs"
        config.STAGING_DIR = self.tmp_path / "staging"
        config.APP_VERSION = "0.2.0"
        config.AUTO_UPDATE_REPO = "Santromix03/Kiosko-App"
        config.AUTO_UPDATE_API_BASE = self.server.base_url

    def tearDown(self):
        close_update_logger()
        (
            config.DATA_DIR,
            config.LOGS_DIR,
            config.STAGING_DIR,
            config.APP_VERSION,
            config.AUTO_UPDATE_REPO,
            config.AUTO_UPDATE_API_BASE,
        ) = self._orig
        self.server.close()
        self.tmp.cleanup()

    def _publish_fake_release(self, tag: str, target: str, archive_bytes: bytes, override_sha: str | None = None):
        asset_name = expected_asset_name(tag, target)
        sha = override_sha or hashlib.sha256(archive_bytes).hexdigest()
        sums = f"{sha}  {asset_name}\n".encode()
        release = {
            "tag_name": tag,
            "draft": False,
            "prerelease": False,
            "published_at": "2026-12-13T00:00:00Z",
            "assets": [
                {
                    "name": asset_name,
                    "browser_download_url": f"{self.server.base_url}/dl/{asset_name}",
                    "size": len(archive_bytes),
                },
                {
                    "name": "SHA256SUMS.txt",
                    "browser_download_url": f"{self.server.base_url}/dl/SHA256SUMS.txt",
                    "size": len(sums),
                },
            ],
        }
        self.server.set_route(
            "/repos/Santromix03/Kiosko-App/releases/latest",
            200,
            json.dumps(release).encode(),
            {"Content-Type": "application/json"},
        )
        self.server.set_route(f"/dl/{asset_name}", 200, archive_bytes)
        self.server.set_route("/dl/SHA256SUMS.txt", 200, sums)
        return asset_name, sha

    def test_download_verify_and_extract_targz(self):
        tag = "v0.3.0"
        archive = _make_targz_bytes({
            f"Kiosko-{tag}-linux-arm64/Kiosko": b"ELF-BINARY",
            f"Kiosko-{tag}-linux-arm64/.env.example": b"NOMBRE_LOCAL=Test",
            f"Kiosko-{tag}-linux-arm64/.env": b"SHOULD_BE_STRIPPED",
        })
        _, sha = self._publish_fake_release(tag, "linux-arm64", archive)

        check_res, prep_res = update_service.check_and_prepare_update(
            force=True, dry_run=False, target="linux-arm64", min_free_bytes=1024
        )
        self.assertEqual(check_res.status, "update_available")
        self.assertIsNotNone(prep_res)
        self.assertTrue(prep_res.ok)
        self.assertEqual(prep_res.sha256, sha)
        self.assertTrue((prep_res.staged_dir / "Kiosko").is_file())
        self.assertFalse((prep_res.staged_dir / ".env").exists())

        state = update_service.load_update_state()
        self.assertEqual(state["pending_update"]["tag_name"], tag)

    def test_rejects_bad_sha256_and_deletes_archive(self):
        tag = "v0.3.0"
        archive = _make_zip_bytes({f"Kiosko-{tag}-windows-x64/Kiosko.exe": b"PE-DATA"})
        asset_name, _ = self._publish_fake_release(tag, "windows-x64", archive, override_sha="0" * 64)

        check_res = update_service.check_for_update(force=True, target="windows-x64")
        prep_res = update_service.prepare_update(
            check_res.release, target="windows-x64", min_free_bytes=1024, retries=1
        )
        self.assertFalse(prep_res.ok)
        self.assertIn("SHA256", prep_res.message)
        self.assertFalse((config.STAGING_DIR / "downloads" / asset_name).exists())
        self.assertFalse((config.STAGING_DIR / "unpacked" / tag).exists())

    def test_rejects_zip_slip_path_traversal(self):
        tag = "v0.3.0"
        archive = _make_zip_bytes({
            "../evil.txt": b"boom",
            f"Kiosko-{tag}-windows-x64/Kiosko.exe": b"PE",
        })
        self._publish_fake_release(tag, "windows-x64", archive)

        check_res = update_service.check_for_update(force=True, target="windows-x64")
        prep_res = update_service.prepare_update(
            check_res.release, target="windows-x64", min_free_bytes=1024
        )
        self.assertFalse(prep_res.ok)
        self.assertIn("Path traversal", prep_res.message)

    def test_retries_transient_error_and_leaves_no_part_file(self):
        tag = "v0.3.0"
        archive = _make_zip_bytes({f"Kiosko-{tag}-windows-x64/Kiosko.exe": b"OK-BIN"})
        asset_name, _ = self._publish_fake_release(tag, "windows-x64", archive)
        self.server.set_sequence(
            f"/dl/{asset_name}",
            [
                (500, {}, b"err1"),
                (200, {}, archive),
            ],
        )

        check_res = update_service.check_for_update(force=True, target="windows-x64")
        prep_res = update_service.prepare_update(
            check_res.release, target="windows-x64", min_free_bytes=1024, retries=2, backoff_seconds=0.01
        )
        self.assertTrue(prep_res.ok)
        self.assertFalse((config.STAGING_DIR / "downloads" / f"{asset_name}.part").exists())

    def test_rejects_insufficient_disk_space(self):
        tag = "v0.3.0"
        archive = _make_zip_bytes({f"Kiosko-{tag}-windows-x64/Kiosko.exe": b"OK-BIN"})
        self._publish_fake_release(tag, "windows-x64", archive)

        check_res = update_service.check_for_update(force=True, target="windows-x64")
        prep_res = update_service.prepare_update(
            check_res.release,
            target="windows-x64",
            min_free_bytes=10**18,  # imposible en cualquier disco
        )
        self.assertFalse(prep_res.ok)
        self.assertIn("Espacio insuficiente", prep_res.message)

    def test_dry_run_leaves_no_persistent_state(self):
        tag = "v0.3.0"
        archive = _make_zip_bytes({f"Kiosko-{tag}-windows-x64/Kiosko.exe": b"OK-BIN"})
        self._publish_fake_release(tag, "windows-x64", archive)

        check_res, prep_res = update_service.check_and_prepare_update(
            force=True, dry_run=True, target="windows-x64", min_free_bytes=1024
        )
        self.assertEqual(check_res.status, "update_available")
        self.assertIsNotNone(prep_res)
        self.assertTrue(prep_res.ok)
        self.assertTrue(prep_res.dry_run)
        self.assertFalse(update_service.state_path().exists())
        self.assertFalse((config.STAGING_DIR / "unpacked" / tag).exists())
        self.assertFalse((config.STAGING_DIR / "dry_run" / tag).exists())


if __name__ == "__main__":
    unittest.main()
