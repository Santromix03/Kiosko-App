from datetime import datetime
import os
from pathlib import Path
import shutil
import sys
import tempfile
import unittest
import warnings

import config
from services import update_applier, update_service
from services.update_logger import close_update_logger


def _dir_link_swap(link_path: Path, target_dir: Path) -> None:
    """Emula swap atómico de 'current' en Windows sin privilegios de symlink."""
    marker = link_path.with_name(f"{link_path.name}.target")
    marker.write_text(str(target_dir.resolve()), encoding="utf-8")
    if link_path.exists():
        shutil.rmtree(link_path)
    shutil.copytree(target_dir, link_path)


class WindowAndStartupTests(unittest.TestCase):
    def test_empty_window_allows_any_time(self):
        self.assertTrue(update_service.is_within_update_window(""))
        self.assertTrue(update_service.is_within_update_window(None))

    def test_normal_and_overnight_windows(self):
        t_0300 = datetime(2026, 12, 13, 3, 0)
        t_1400 = datetime(2026, 12, 13, 14, 0)
        t_2330 = datetime(2026, 12, 13, 23, 30)

        self.assertTrue(update_service.is_within_update_window("02:00-05:00", t_0300))
        self.assertFalse(update_service.is_within_update_window("02:00-05:00", t_1400))

        self.assertTrue(update_service.is_within_update_window("23:00-04:00", t_2330))
        self.assertTrue(update_service.is_within_update_window("23:00-04:00", t_0300))
        self.assertFalse(update_service.is_within_update_window("23:00-04:00", t_1400))

    def test_invalid_window_fails_safe(self):
        self.assertFalse(update_service.is_within_update_window("bad-format"))
        self.assertFalse(update_service.is_within_update_window("25:00-26:00"))


class ApplyAndRollbackTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._orig = (
            config.DATA_DIR,
            config.LOGS_DIR,
            config.STAGING_DIR,
            config.RELEASES_DIR,
            config.APP_VERSION,
        )
        config.DATA_DIR = self.root
        config.LOGS_DIR = self.root / "logs"
        config.STAGING_DIR = self.root / "staging"
        config.RELEASES_DIR = self.root / "releases"
        config.APP_VERSION = "0.2.0"

        # Instalación previa simulada + datos persistentes (.env, cache, tickets)
        (self.root / ".env").write_text("NOMBRE_LOCAL=Mi Cafe\n", encoding="utf-8")
        (self.root / "cache").mkdir()
        (self.root / "cache" / "img.jpg").write_bytes(b"img")
        (self.root / "tickets").mkdir()
        (self.root / "tickets" / "t1.png").write_bytes(b"png")

        self.prev_dir = config.RELEASES_DIR / "v0.2.0"
        self.prev_dir.mkdir(parents=True)
        (self.prev_dir / "version.txt").write_text("v0.2.0", encoding="utf-8")
        (self.root / "releases" / "v0.1.0").mkdir(parents=True)
        (self.root / "releases" / "v0.1.0" / "version.txt").write_text("v0.1.0", encoding="utf-8")

        self.staged_dir = config.STAGING_DIR / "unpacked" / "v0.3.0"
        self.staged_dir.mkdir(parents=True)
        (self.staged_dir / "version.txt").write_text("v0.3.0", encoding="utf-8")

    def tearDown(self):
        close_update_logger()
        (
            config.DATA_DIR,
            config.LOGS_DIR,
            config.STAGING_DIR,
            config.RELEASES_DIR,
            config.APP_VERSION,
        ) = self._orig
        self.tmp.cleanup()

    def _prepare_job(self):
        update_service.save_update_state({
            "pending_update": {
                "tag_name": "v0.3.0",
                "version": "0.3.0",
                "staged_dir": str(self.staged_dir),
            },
            "applying_update": {
                "tag_name": "v0.3.0",
                "version": "0.3.0",
                "staged_dir": str(self.staged_dir),
                "previous_dir": str(self.prev_dir),
            },
        })

    def test_successful_apply_preserves_data_and_previous_release(self):
        self._prepare_job()
        ok_file = update_applier.startup_ok_path()

        def cmd_builder(release_dir: Path) -> list[str]:
            code = (
                "import os, pathlib, time; "
                f"pathlib.Path({str(ok_file)!r}).write_text(f'{{os.getpid()}}:0.3.0'); "
                "time.sleep(0.8)"
            )
            return [sys.executable, "-c", code]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            rc = update_applier.run_updater_worker(
                wait_pid=0,
                healthcheck_timeout=5.0,
                swap_fn=_dir_link_swap,
                cmd_builder=cmd_builder,
                relaunch_on_rollback=False,
            )
        log_text = (config.LOGS_DIR / "updater.log").read_text(encoding="utf-8")
        self.assertEqual(rc, 0, log_text)
        self.assertEqual((self.root / "current" / "version.txt").read_text(), "v0.3.0")
        # Conserva v0.2.0 para rollback y limpia v0.1.0 antigua
        self.assertTrue((config.RELEASES_DIR / "v0.3.0").is_dir())
        self.assertTrue(self.prev_dir.is_dir())
        self.assertFalse((config.RELEASES_DIR / "v0.1.0").exists())
        # Nunca pierde .env, cache ni tickets
        self.assertEqual((self.root / ".env").read_text(), "NOMBRE_LOCAL=Mi Cafe\n")
        self.assertTrue((self.root / "cache" / "img.jpg").is_file())
        self.assertTrue((self.root / "tickets" / "t1.png").is_file())

        state = update_service.load_update_state()
        self.assertEqual(state.get("last_good_version"), "0.3.0")
        self.assertNotIn("pending_update", state)
        import time
        time.sleep(1.0)  # deja que el subproceso de prueba libere cwd en Windows antes de cleanup

    def test_crash_on_startup_triggers_automatic_rollback(self):
        self._prepare_job()
        relaunch_marker = self.root / "relaunched.txt"

        def cmd_builder(release_dir: Path) -> list[str]:
            ver = (release_dir / "version.txt").read_text().strip()
            if ver == "v0.3.0":
                return [sys.executable, "-c", "import sys; sys.exit(1)"]
            code = f"import pathlib; pathlib.Path({str(relaunch_marker)!r}).write_text({ver!r})"
            return [sys.executable, "-c", code]

        with warnings.catch_warnings():
            warnings.simplefilter("ignore", ResourceWarning)
            rc = update_applier.run_updater_worker(
                wait_pid=0,
                healthcheck_timeout=3.0,
                swap_fn=_dir_link_swap,
                cmd_builder=cmd_builder,
                relaunch_on_rollback=True,
            )
        self.assertEqual(rc, 1)
        self.assertEqual((self.root / "current" / "version.txt").read_text(), "v0.2.0")
        state = update_service.load_update_state()
        self.assertIn("0.3.0", state.get("failed_versions", []))
        self.assertNotIn("pending_update", state)
        # Espera breve a que el proceso de rollback escriba el marcador
        import time
        for _ in range(20):
            if relaunch_marker.exists():
                break
            time.sleep(0.1)
        self.assertEqual(relaunch_marker.read_text(), "v0.2.0")

    def test_hang_without_startup_ok_triggers_automatic_rollback(self):
        self._prepare_job()

        def cmd_builder(_release_dir: Path) -> list[str]:
            # Se queda colgado sin escribir .startup_ok
            return [sys.executable, "-c", "import time; time.sleep(10)"]

        rc = update_applier.run_updater_worker(
            wait_pid=0,
            healthcheck_timeout=0.8,
            swap_fn=_dir_link_swap,
            cmd_builder=cmd_builder,
            relaunch_on_rollback=False,
        )
        self.assertEqual(rc, 1)
        self.assertEqual((self.root / "current" / "version.txt").read_text(), "v0.2.0")
        state = update_service.load_update_state()
        self.assertIn("0.3.0", state.get("failed_versions", []))


if __name__ == "__main__":
    unittest.main()
