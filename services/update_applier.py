from datetime import datetime, timezone
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from typing import Callable

import config
from services.update_logger import get_update_logger
from services.update_service import (
    get_valid_pending_update,
    is_within_update_window,
    load_update_state,
    save_update_state,
)

WAIT_PARENT_TIMEOUT = 30.0
HEALTHCHECK_TIMEOUT = 15.0
KEEP_RELEASES = 2


def startup_ok_path() -> Path:
    return config.DATA_DIR / ".startup_ok"


def mark_startup_healthy() -> None:
    """Marca que la app arrancó bien (evita rollback automático)."""
    path = startup_ok_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{os.getpid()}:{config.APP_VERSION}", encoding="utf-8")


def clean_pyinstaller_env() -> dict[str, str]:
    """Limpia variables internas de PyInstaller antes de lanzar otra versión."""
    env = os.environ.copy()
    if "LD_LIBRARY_PATH_ORIG" in env:
        env["LD_LIBRARY_PATH"] = env["LD_LIBRARY_PATH_ORIG"]
    else:
        env.pop("LD_LIBRARY_PATH", None)
    env.pop("_MEIPASS2", None)
    return env


def current_link_path() -> Path:
    return config.DATA_DIR / "current"


def can_apply_updates() -> tuple[bool, str]:
    """Solo aplica swap real en Linux/Raspberry Pi empaquetado con estructura releases/ + current."""
    if not sys.platform.startswith("linux"):
        return False, "La aplicación automática de actualizaciones solo está habilitada en Linux/Raspberry Pi."
    if not config.FROZEN:
        return False, "Ejecución desde código fuente: solo modo detección/simulación."

    link = current_link_path()
    has_layout = link.is_symlink() or config.BASE_DIR.parent == config.RELEASES_DIR
    if not has_layout:
        return (
            False,
            f"Estructura sin enlace '{link}' ni carpeta '{config.RELEASES_DIR}'. "
            "Migra la instalación según el README para activar el swap atómico.",
        )
    return True, "OK"


def atomic_symlink_swap(link_path: Path, target_dir: Path) -> None:
    """Cambia un enlace simbólico de forma atómica (POSIX rename)."""
    link_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_link = link_path.with_name(f".{link_path.name}.tmp.{os.getpid()}")
    if tmp_link.is_symlink() or tmp_link.exists():
        tmp_link.unlink()

    rel_target = os.path.relpath(target_dir, link_path.parent)
    os.symlink(rel_target, tmp_link)
    os.replace(tmp_link, link_path)


def _is_pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def _wait_for_pid_exit(pid: int, timeout: float) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if not _is_pid_alive(pid):
            return True
        time.sleep(0.25)
    return not _is_pid_alive(pid)


def _prune_old_releases(keep_dirs: set[Path]) -> None:
    if not config.RELEASES_DIR.is_dir():
        return
    resolved_keep = {p.resolve() for p in keep_dirs if p.exists()}
    candidates = [p for p in config.RELEASES_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")]
    candidates.sort(key=lambda p: p.stat().st_mtime, reverse=True)

    kept_extra = 0
    for cand in candidates:
        if cand.resolve() in resolved_keep:
            continue
        if len(resolved_keep) + kept_extra < KEEP_RELEASES:
            kept_extra += 1
            continue
        shutil.rmtree(cand, ignore_errors=True)


def _record_failed_version(version: str) -> None:
    state = load_update_state()
    failed = list(state.get("failed_versions") or [])
    if version and version not in failed:
        failed.append(version)
    state["failed_versions"] = failed
    state.pop("pending_update", None)
    state.pop("applying_update", None)
    save_update_state(state)


def launch_updater_worker(wait_pid: int, pending: dict) -> bool:
    """Lanza el proceso actualizador desacoplado para aplicar pending_update."""
    log = get_update_logger()
    link = current_link_path()
    previous_dir = link.resolve() if link.is_symlink() else config.BASE_DIR.resolve()

    state = load_update_state()
    state["applying_update"] = {
        "tag_name": pending["tag_name"],
        "version": pending["version"],
        "staged_dir": pending["staged_dir"],
        "previous_dir": str(previous_dir),
        "started_at": datetime.now(timezone.utc).isoformat(),
    }
    save_update_state(state)

    cmd = [sys.executable]
    if not config.FROZEN:
        cmd.append(str(Path(__file__).resolve().parent.parent / "main_cliente.py"))
    cmd.extend(["--updater-worker", "--wait-pid", str(wait_pid)])

    log.info(
        "Iniciando actualizador hacia %s (esperando cierre de PID %d)...",
        pending["tag_name"],
        wait_pid,
    )
    subprocess.Popen(
        cmd,
        cwd=str(config.DATA_DIR),
        env=clean_pyinstaller_env(),
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    return True


def maybe_apply_pending_on_startup() -> bool:
    """Si hay una actualización lista en staging al arrancar, lanza el swap antes de abrir la UI."""
    if not config.AUTO_UPDATE_ENABLED:
        return False
    ok, _ = can_apply_updates()
    if not ok:
        return False
    if not is_within_update_window(config.AUTO_UPDATE_WINDOW):
        return False

    pending = get_valid_pending_update()
    if not pending:
        return False

    get_update_logger().info(
        "Actualización pendiente detectada al arrancar (%s); aplicando antes de abrir la interfaz.",
        pending["tag_name"],
    )
    return launch_updater_worker(os.getpid(), pending)


def _default_launch_cmd(release_dir: Path) -> list[str]:
    binary = "Kiosko.exe" if sys.platform.startswith("win") else "Kiosko"
    return [str(release_dir / binary)]


def run_updater_worker(
    wait_pid: int,
    healthcheck_timeout: float = HEALTHCHECK_TIMEOUT,
    wait_parent_timeout: float = WAIT_PARENT_TIMEOUT,
    swap_fn: Callable[[Path, Path], None] = atomic_symlink_swap,
    cmd_builder: Callable[[Path], list[str]] = _default_launch_cmd,
    relaunch_on_rollback: bool = True,
) -> int:
    """Ejecutado por --updater-worker: espera cierre, aplica swap atómico y verifica arranque."""
    log = get_update_logger()
    state = load_update_state()
    job = state.get("applying_update")
    if not isinstance(job, dict):
        log.error("Worker iniciado sin trabajo applying_update en update_state.json")
        return 1

    target_tag = str(job.get("tag_name") or "")
    target_version = str(job.get("version") or "")
    staged_dir = Path(str(job.get("staged_dir") or ""))
    previous_dir = Path(str(job.get("previous_dir") or ""))
    link = current_link_path()

    if wait_pid > 0 and not _wait_for_pid_exit(wait_pid, wait_parent_timeout):
        log.error("La app (PID %d) no cerró a tiempo; actualización %s pospuesta.", wait_pid, target_tag)
        state.pop("applying_update", None)
        save_update_state(state)
        return 1

    if not staged_dir.is_dir():
        log.error("Carpeta staged no encontrada: %s", staged_dir)
        state.pop("applying_update", None)
        state.pop("pending_update", None)
        save_update_state(state)
        return 1

    new_release_dir = config.RELEASES_DIR / target_tag
    try:
        config.RELEASES_DIR.mkdir(parents=True, exist_ok=True)
        if new_release_dir.exists():
            shutil.rmtree(new_release_dir)
        shutil.move(str(staged_dir), str(new_release_dir))

        swap_fn(link, new_release_dir)
        log.info("Enlace 'current' actualizado a %s", target_tag)
    except Exception as exc:
        log.error("Fallo preparando carpeta o enlace para %s: %s", target_tag, exc)
        if previous_dir.is_dir():
            try:
                swap_fn(link, previous_dir)
            except Exception:
                pass
        _record_failed_version(target_version)
        return 1

    ok_file = startup_ok_path()
    ok_file.unlink(missing_ok=True)

    launch_target = link if link.exists() else new_release_dir
    cmd = cmd_builder(launch_target)
    try:
        proc = subprocess.Popen(
            cmd,
            cwd=str(config.DATA_DIR),
            env=clean_pyinstaller_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    except Exception as exc:
        log.error("No se pudo arrancar %s: %s", target_tag, exc)
        proc = None

    healthy = False
    if proc is not None:
        deadline = time.monotonic() + healthcheck_timeout
        while time.monotonic() < deadline:
            if ok_file.is_file():
                content = ok_file.read_text(encoding="utf-8", errors="ignore").strip()
                if content == target_version or content.endswith(f":{target_version}"):
                    healthy = True
                    break
            if proc.poll() is not None:
                log.error("La versión %s terminó prematuramente (código=%s).", target_tag, proc.returncode)
                break
            time.sleep(0.25)

        if not healthy and proc.poll() is None:
            log.error("La versión %s no confirmó arranque sano en %.1fs.", target_tag, healthcheck_timeout)
            proc.terminate()
            try:
                proc.wait(timeout=3.0)
            except subprocess.TimeoutExpired:
                proc.kill()

    if healthy:
        state = load_update_state()
        state.pop("applying_update", None)
        state.pop("pending_update", None)
        state["last_good_version"] = target_version
        state["last_updated_at"] = datetime.now(timezone.utc).isoformat()
        save_update_state(state)

        _prune_old_releases({new_release_dir, previous_dir})
        shutil.rmtree(config.STAGING_DIR / "downloads", ignore_errors=True)
        shutil.rmtree(config.STAGING_DIR / "unpacked", ignore_errors=True)
        log.info("Actualización a %s verificada y completada con éxito.", target_tag)
        return 0

    # Rollback automático
    log.error("Ejecutando rollback automático a %s tras fallo de %s.", previous_dir.name, target_tag)
    if previous_dir.is_dir():
        swap_fn(link, previous_dir)
    _record_failed_version(target_version)

    if relaunch_on_rollback and previous_dir.is_dir():
        rb_target = link if link.exists() else previous_dir
        subprocess.Popen(
            cmd_builder(rb_target),
            cwd=str(config.DATA_DIR),
            env=clean_pyinstaller_env(),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
    return 1
