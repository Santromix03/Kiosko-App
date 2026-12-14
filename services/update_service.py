from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import shutil
import threading
import tarfile
import time
from urllib.parse import urlparse
import zipfile

import httpx

import config
from core.version import (
    current_target,
    expected_asset_name,
    is_newer_version,
    parse_semver,
)
from services.update_logger import get_update_logger

CHECKSUMS_ASSET_NAME = "SHA256SUMS.txt"
SIGNATURE_ASSET_NAME = "SHA256SUMS.txt.sig"
# Reservado para firma Ed25519 del manifiesto SHA256SUMS.txt (vacío = verificación solo SHA256).
ED25519_PUBLIC_KEY_HEX = ""

_SHA256_LINE_RE = re.compile(r"^\s*([0-9a-fA-F]{64})\s+[* ]?(.+?)\s*$")
_WINDOW_RE = re.compile(r"^\s*(\d{1,2}):(\d{2})\s*-\s*(\d{1,2}):(\d{2})\s*$")
_PREPARE_LOCK = threading.Lock()


@dataclass(frozen=True)
class ReleaseInfo:
    tag_name: str
    version: str
    prerelease: bool
    published_at: str
    asset_name: str
    asset_url: str
    asset_size: int
    checksums_url: str | None = None
    signature_url: str | None = None


@dataclass(frozen=True)
class UpdateCheckResult:
    status: str  # update_available | up_to_date | skipped_failed | no_release | rate_limited | disabled | error
    current_version: str
    release: ReleaseInfo | None = None
    message: str = ""
    from_cache: bool = False


@dataclass(frozen=True)
class PrepareResult:
    ok: bool
    release: ReleaseInfo
    staged_dir: Path | None = None
    sha256: str = ""
    dry_run: bool = False
    message: str = ""


def state_path() -> Path:
    return config.DATA_DIR / "update_state.json"


def load_update_state() -> dict:
    path = state_path()
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_update_state(state: dict) -> None:
    path = state_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _is_allowed_url(url: str | None, api_base: str) -> bool:
    if not url or not isinstance(url, str):
        return False
    parsed = urlparse(url)
    if parsed.scheme == "https":
        return True
    # Solo permite HTTP plano cuando apunta explícitamente a un servidor local de pruebas.
    api_host = urlparse(api_base).hostname or ""
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost", "::1") and api_host in ("127.0.0.1", "localhost", "::1"):
        return True
    return False


def _parse_release(data: dict, api_base: str, target: str) -> ReleaseInfo | None:
    if not isinstance(data, dict) or data.get("draft"):
        return None
    tag = str(data.get("tag_name") or "").strip()
    if not tag:
        return None
    try:
        ver = str(parse_semver(tag))
    except ValueError:
        return None

    want_asset = expected_asset_name(tag, target)
    assets = data.get("assets")
    if not isinstance(assets, list):
        assets = []

    asset_url = ""
    asset_size = 0
    checksums_url = None
    signature_url = None

    for item in assets:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "")
        url = item.get("browser_download_url")
        if not _is_allowed_url(url, api_base):
            continue
        if name == want_asset:
            asset_url = url
            asset_size = int(item.get("size") or 0)
        elif name == CHECKSUMS_ASSET_NAME:
            checksums_url = url
        elif name == SIGNATURE_ASSET_NAME:
            signature_url = url

    return ReleaseInfo(
        tag_name=tag,
        version=ver,
        prerelease=bool(data.get("prerelease", False)),
        published_at=str(data.get("published_at") or ""),
        asset_name=want_asset,
        asset_url=asset_url,
        asset_size=asset_size,
        checksums_url=checksums_url,
        signature_url=signature_url,
    )


def _pick_best_release(payload: object, api_base: str, target: str, allow_prerelease: bool) -> ReleaseInfo | None:
    if isinstance(payload, dict):
        rel = _parse_release(payload, api_base, target)
        if rel and (allow_prerelease or not rel.prerelease):
            return rel
        return None

    if not isinstance(payload, list):
        return None

    candidates: list[ReleaseInfo] = []
    for entry in payload:
        rel = _parse_release(entry, api_base, target)
        if rel and (allow_prerelease or not rel.prerelease):
            candidates.append(rel)

    if not candidates:
        return None
    candidates.sort(key=lambda r: parse_semver(r.version), reverse=True)
    return candidates[0]


def _evaluate_release(
    release: ReleaseInfo | None,
    current_version: str,
    allow_prerelease: bool,
    target: str,
    state: dict,
    from_cache: bool,
) -> UpdateCheckResult:
    log = get_update_logger()
    if release is None:
        log.info("Sin releases compatibles publicados (actual=%s)", current_version)
        return UpdateCheckResult(
            status="no_release",
            current_version=current_version,
            message="No hay releases compatibles publicados.",
            from_cache=from_cache,
        )

    if not is_newer_version(release.version, current_version, allow_prerelease=allow_prerelease):
        log.info(
            "Versión al día: actual=%s, remoto=%s%s",
            current_version,
            release.tag_name,
            " (cache 304)" if from_cache else "",
        )
        return UpdateCheckResult(
            status="up_to_date",
            current_version=current_version,
            release=release,
            message=f"Ya estás en la última versión ({current_version}).",
            from_cache=from_cache,
        )

    failed = set(state.get("failed_versions") or [])
    if release.version in failed or release.tag_name in failed:
        msg = f"La versión {release.tag_name} fue omitida porque falló al arrancar anteriormente."
        log.warning(msg)
        return UpdateCheckResult(
            status="skipped_failed",
            current_version=current_version,
            release=release,
            message=msg,
            from_cache=from_cache,
        )

    if not release.asset_url:
        msg = f"Release {release.tag_name} encontrado, pero no contiene el paquete {release.asset_name} ({target})."
        log.warning(msg)
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            release=release,
            message=msg,
            from_cache=from_cache,
        )

    log.info(
        "Actualización disponible: actual=%s -> nueva=%s (%s)%s",
        current_version,
        release.tag_name,
        release.asset_name,
        " [cache 304]" if from_cache else "",
    )
    return UpdateCheckResult(
        status="update_available",
        current_version=current_version,
        release=release,
        message=f"Nueva versión disponible: {release.tag_name} (actual: {current_version}).",
        from_cache=from_cache,
    )


def check_for_update(
    force: bool = False,
    api_base: str | None = None,
    target: str | None = None,
    use_etag: bool = True,
    persist_state: bool = True,
) -> UpdateCheckResult:
    """Consulta el último release en GitHub de forma tolerante a fallos."""
    log = get_update_logger()
    current_version = config.APP_VERSION

    if not force and not config.AUTO_UPDATE_ENABLED:
        return UpdateCheckResult(
            status="disabled",
            current_version=current_version,
            message="Actualización automática desactivada en .env.",
        )

    base = (api_base or config.AUTO_UPDATE_API_BASE).rstrip("/")
    repo = config.AUTO_UPDATE_REPO
    allow_pre = config.AUTO_UPDATE_PRERELEASE
    tgt = target or current_target()
    state = load_update_state()
    etag_key = f"{base}|{repo}|{int(allow_pre)}|{tgt}"

    endpoint = (
        f"{base}/repos/{repo}/releases?per_page=10"
        if allow_pre
        else f"{base}/repos/{repo}/releases/latest"
    )
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": f"Kiosko-App/{current_version}",
    }
    if use_etag and state.get("etag_key") == etag_key and state.get("etag"):
        headers["If-None-Match"] = state["etag"]

    try:
        resp = httpx.get(endpoint, headers=headers, timeout=10.0, follow_redirects=True)
    except httpx.TimeoutException:
        log.warning("Timeout consultando actualizaciones en %s", endpoint)
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message="Tiempo de espera agotado al buscar actualizaciones.",
        )
    except httpx.RequestError as exc:
        log.warning("Sin conexión al buscar actualizaciones: %s", exc)
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message=f"Error de red al buscar actualizaciones: {exc}",
        )

    now_iso = datetime.now(timezone.utc).isoformat()

    if resp.status_code == 304:
        cached = state.get("cached_release")
        release = ReleaseInfo(**cached) if isinstance(cached, dict) else None
        state["last_check_at"] = now_iso
        result = _evaluate_release(release, current_version, allow_pre, tgt, state, from_cache=True)
        state["last_status"] = result.status
        if persist_state:
            save_update_state(state)
        return result

    if resp.status_code in (403, 429):
        reset_at = resp.headers.get("X-RateLimit-Reset") or resp.headers.get("Retry-After") or "desconocido"
        msg = f"Límite de peticiones de GitHub alcanzado (HTTP {resp.status_code}, reset={reset_at})."
        log.warning(msg)
        state["last_check_at"] = now_iso
        state["last_status"] = "rate_limited"
        if persist_state:
            save_update_state(state)
        return UpdateCheckResult(
            status="rate_limited",
            current_version=current_version,
            message=msg,
        )

    if resp.status_code == 404:
        log.info("No hay releases publicados aún en %s (HTTP 404)", repo)
        state["last_check_at"] = now_iso
        state["last_status"] = "no_release"
        if persist_state:
            save_update_state(state)
        return UpdateCheckResult(
            status="no_release",
            current_version=current_version,
            message="No hay releases publicados en el repositorio.",
        )

    if resp.status_code >= 400:
        msg = f"Respuesta inesperada de GitHub: HTTP {resp.status_code}"
        log.warning(msg)
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message=msg,
        )

    try:
        payload = resp.json()
    except ValueError as exc:
        msg = f"Respuesta JSON inválida al buscar actualizaciones: {exc}"
        log.warning(msg)
        return UpdateCheckResult(
            status="error",
            current_version=current_version,
            message=msg,
        )

    release = _pick_best_release(payload, base, tgt, allow_pre)
    result = _evaluate_release(release, current_version, allow_pre, tgt, state, from_cache=False)

    etag = resp.headers.get("ETag")
    if etag and release is not None:
        state["etag_key"] = etag_key
        state["etag"] = etag
        state["cached_release"] = asdict(release)
    state["last_check_at"] = now_iso
    state["last_status"] = result.status
    if persist_state:
        save_update_state(state)
    return result


# ---------- Descarga, verificación SHA256 y staging (Paso 2) ----------

def parse_sha256sums(text: str) -> dict[str, str]:
    """Parsea un archivo SHA256SUMS.txt estándar: '<hash>  <archivo>'."""
    sums: dict[str, str] = {}
    for line in text.splitlines():
        match = _SHA256_LINE_RE.match(line)
        if not match:
            continue
        digest, raw_name = match.group(1).lower(), match.group(2).strip()
        filename = Path(raw_name).name
        sums[filename] = digest
    return sums


def verify_manifest_signature(checksums_bytes: bytes, signature_bytes: bytes | None) -> bool:
    """Punto de extensión para verificar firma Ed25519 sobre SHA256SUMS.txt.

    Cuando ED25519_PUBLIC_KEY_HEX esté configurada, exigirá y validará SHA256SUMS.txt.sig.
    """
    if not ED25519_PUBLIC_KEY_HEX:
        return True
    if not signature_bytes:
        return False
    raise NotImplementedError("Verificación Ed25519 pendiente de activar")


def compute_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def verify_file_sha256(path: Path, expected_hex: str) -> tuple[bool, str]:
    actual = compute_sha256(path)
    return hmac.compare_digest(actual, expected_hex.lower()), actual


def _required_free_bytes(asset_size: int, min_free_bytes: int | None) -> int:
    if min_free_bytes is not None:
        return min_free_bytes
    # Archivo comprimido + versión descomprimida + margen de seguridad en SD
    return max(asset_size * 3 + 50_000_000, 150_000_000)


def check_disk_space(target_dir: Path, required_bytes: int) -> tuple[bool, int]:
    target_dir.mkdir(parents=True, exist_ok=True)
    free_bytes = shutil.disk_usage(target_dir).free
    return free_bytes >= required_bytes, free_bytes


def _download_file(
    url: str,
    dest: Path,
    expected_size: int = 0,
    retries: int = 3,
    backoff_seconds: float = 1.5,
    timeout: float = 60.0,
) -> None:
    """Descarga un archivo a .part con reintentos y reemplazo atómico al finalizar."""
    log = get_update_logger()
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    last_err: Exception | None = None

    for attempt in range(1, retries + 1):
        part.unlink(missing_ok=True)
        try:
            with httpx.stream("GET", url, timeout=timeout, follow_redirects=True) as resp:
                resp.raise_for_status()
                written = 0
                with part.open("wb") as out:
                    for chunk in resp.iter_bytes(chunk_size=65536):
                        if chunk:
                            out.write(chunk)
                            written += len(chunk)

            if expected_size > 0 and written != expected_size:
                raise IOError(
                    f"Tamaño descargado inesperado: {written} bytes (esperado {expected_size})"
                )

            os.replace(part, dest)
            return
        except (httpx.HTTPError, OSError) as exc:
            last_err = exc
            part.unlink(missing_ok=True)
            log.warning("Intento %d/%d fallido descargando %s: %s", attempt, retries, dest.name, exc)
            if attempt < retries:
                time.sleep(backoff_seconds * attempt)

    raise RuntimeError(f"No se pudo descargar {dest.name} tras {retries} intentos: {last_err}")


def _validate_rel_member(name: str, dest_root: Path) -> Path:
    if not name or name.startswith(("/", "\\")):
        raise ValueError(f"Ruta absoluta prohibida en archivo: {name!r}")
    rel = Path(name)
    if ".." in rel.parts:
        raise ValueError(f"Path traversal prohibido en archivo: {name!r}")
    resolved = (dest_root / rel).resolve()
    root_resolved = dest_root.resolve()
    if resolved != root_resolved and root_resolved not in resolved.parents:
        raise ValueError(f"Entrada fuera de carpeta destino: {name!r}")
    return resolved


def _safe_extract_archive(archive_path: Path, dest_dir: Path, target: str) -> Path:
    """Descomprime .zip o .tar.gz en dest_dir validando rutas y normalizando la carpeta raíz."""
    if dest_dir.exists():
        shutil.rmtree(dest_dir)
    tmp_extract = dest_dir.with_name(f".tmp_{dest_dir.name}")
    if tmp_extract.exists():
        shutil.rmtree(tmp_extract)
    tmp_extract.mkdir(parents=True, exist_ok=True)

    try:
        lower = archive_path.name.lower()
        if lower.endswith(".zip"):
            with zipfile.ZipFile(archive_path, "r") as zf:
                for info in zf.infolist():
                    mode = (info.external_attr >> 16) & 0o170000
                    if mode == 0o120000:
                        raise ValueError(f"Enlace simbólico prohibido en zip: {info.filename!r}")
                    _validate_rel_member(info.filename, tmp_extract)
                zf.extractall(tmp_extract)
        elif lower.endswith((".tar.gz", ".tgz")):
            with tarfile.open(archive_path, "r:gz") as tf:
                members = tf.getmembers()
                for m in members:
                    if m.issym() or m.islnk() or m.ischr() or m.isblk() or m.isfifo():
                        raise ValueError(f"Entrada no permitida en tar.gz: {m.name!r}")
                    _validate_rel_member(m.name, tmp_extract)
                try:
                    tf.extractall(tmp_extract, filter="data")
                except TypeError:
                    tf.extractall(tmp_extract)
        else:
            raise ValueError(f"Formato de paquete no soportado: {archive_path.name}")

        # Si el paquete viene envuelto en una única carpeta raíz (Kiosko-vX.Y.Z-target/), la aplanamos.
        entries = list(tmp_extract.iterdir())
        content_root = entries[0] if len(entries) == 1 and entries[0].is_dir() else tmp_extract

        binary_name = "Kiosko.exe" if target.startswith("windows") else "Kiosko"
        binary_path = content_root / binary_name
        if not binary_path.is_file():
            raise FileNotFoundError(f"El paquete no contiene el ejecutable esperado: {binary_name}")

        # Nunca permitir que un archivo .env dentro del paquete pise el .env del local.
        accidental_env = content_root / ".env"
        if accidental_env.exists():
            accidental_env.unlink()

        if os.name == "posix":
            os.chmod(binary_path, 0o755)

        dest_dir.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(content_root), str(dest_dir))
    finally:
        if tmp_extract.exists():
            shutil.rmtree(tmp_extract, ignore_errors=True)

    return dest_dir


def prepare_update(
    release: ReleaseInfo,
    dry_run: bool = False,
    target: str | None = None,
    min_free_bytes: int | None = None,
    retries: int = 3,
    backoff_seconds: float = 1.5,
) -> PrepareResult:
    """Descarga, verifica SHA256 y extrae el paquete a staging sin tocar la app activa."""
    log = get_update_logger()
    tgt = target or current_target()

    if not release.asset_url:
        msg = f"Release {release.tag_name} sin URL de descarga para {tgt}."
        log.error(msg)
        return PrepareResult(ok=False, release=release, dry_run=dry_run, message=msg)

    if not release.checksums_url:
        msg = f"Release {release.tag_name} rechazado: no incluye {CHECKSUMS_ASSET_NAME}."
        log.error(msg)
        return PrepareResult(ok=False, release=release, dry_run=dry_run, message=msg)

    dry_root = config.STAGING_DIR / "dry_run" / release.tag_name
    downloads_dir = (dry_root / "downloads") if dry_run else (config.STAGING_DIR / "downloads")
    needed = _required_free_bytes(release.asset_size, min_free_bytes)
    has_space, free_bytes = check_disk_space(downloads_dir, needed)
    if not has_space:
        if dry_run:
            shutil.rmtree(dry_root, ignore_errors=True)
        msg = (
            f"Espacio insuficiente en disco para actualizar a {release.tag_name}: "
            f"libres {free_bytes // (1024 * 1024)} MB, requeridos {needed // (1024 * 1024)} MB."
        )
        log.error(msg)
        return PrepareResult(ok=False, release=release, dry_run=dry_run, message=msg)

    checksums_path = downloads_dir / f"{release.tag_name}-{CHECKSUMS_ASSET_NAME}"
    signature_path = downloads_dir / f"{release.tag_name}-{SIGNATURE_ASSET_NAME}"
    archive_path = downloads_dir / release.asset_name

    try:
        _download_file(
            release.checksums_url,
            checksums_path,
            retries=retries,
            backoff_seconds=backoff_seconds,
            timeout=20.0,
        )
        checksums_bytes = checksums_path.read_bytes()

        signature_bytes = None
        if release.signature_url:
            _download_file(
                release.signature_url,
                signature_path,
                retries=retries,
                backoff_seconds=backoff_seconds,
                timeout=20.0,
            )
            signature_bytes = signature_path.read_bytes()

        if not verify_manifest_signature(checksums_bytes, signature_bytes):
            msg = f"Firma inválida en {CHECKSUMS_ASSET_NAME} para {release.tag_name}."
            log.error(msg)
            return PrepareResult(ok=False, release=release, dry_run=dry_run, message=msg)

        sums = parse_sha256sums(checksums_bytes.decode("utf-8", errors="replace"))
        expected_hash = sums.get(release.asset_name)
        if not expected_hash:
            msg = f"{CHECKSUMS_ASSET_NAME} no contiene entrada para {release.asset_name}."
            log.error(msg)
            return PrepareResult(ok=False, release=release, dry_run=dry_run, message=msg)

        reused = False
        if not dry_run and archive_path.is_file():
            ok_cached, _ = verify_file_sha256(archive_path, expected_hash)
            if ok_cached:
                reused = True
            else:
                archive_path.unlink(missing_ok=True)

        if not reused:
            log.info("Descargando %s (%s)...", release.asset_name, release.tag_name)
            _download_file(
                release.asset_url,
                archive_path,
                expected_size=release.asset_size,
                retries=retries,
                backoff_seconds=backoff_seconds,
            )

        ok_hash, actual_hash = verify_file_sha256(archive_path, expected_hash)
        if not ok_hash:
            archive_path.unlink(missing_ok=True)
            msg = (
                f"Verificación SHA256 fallida para {release.asset_name}: "
                f"esperado={expected_hash}, obtenido={actual_hash}."
            )
            log.error(msg)
            return PrepareResult(ok=False, release=release, dry_run=dry_run, message=msg)

        log.info("SHA256 verificado correctamente para %s (%s)", release.asset_name, actual_hash[:12])

        if dry_run:
            dry_unpacked = dry_root / "unpacked"
            _safe_extract_archive(archive_path, dry_unpacked, tgt)
            msg = (
                f"Simulación completada sin cambios: {release.tag_name} verificado (SHA256={actual_hash[:12]}...) "
                "y extraído correctamente."
            )
            log.info(msg)
            return PrepareResult(
                ok=True,
                release=release,
                staged_dir=None,
                sha256=actual_hash,
                dry_run=True,
                message=msg,
            )

        staged_dir = config.STAGING_DIR / "unpacked" / release.tag_name
        _safe_extract_archive(archive_path, staged_dir, tgt)

        state = load_update_state()
        state["pending_update"] = {
            "tag_name": release.tag_name,
            "version": release.version,
            "asset_name": release.asset_name,
            "sha256": actual_hash,
            "staged_dir": str(staged_dir),
            "prepared_at": datetime.now(timezone.utc).isoformat(),
        }
        save_update_state(state)

        msg = f"Actualización {release.tag_name} verificada y lista en staging."
        log.info(msg)
        return PrepareResult(
            ok=True,
            release=release,
            staged_dir=staged_dir,
            sha256=actual_hash,
            dry_run=False,
            message=msg,
        )
    except Exception as exc:
        msg = f"Error preparando actualización {release.tag_name}: {exc}"
        log.error(msg)
        return PrepareResult(ok=False, release=release, dry_run=dry_run, message=msg)
    finally:
        if dry_run and dry_root.exists():
            shutil.rmtree(dry_root, ignore_errors=True)


def check_and_prepare_update(
    force: bool = False,
    dry_run: bool = False,
    api_base: str | None = None,
    target: str | None = None,
    min_free_bytes: int | None = None,
) -> tuple[UpdateCheckResult, PrepareResult | None]:
    """Busca actualización y, si existe, la descarga y verifica en staging."""
    check_res = check_for_update(
        force=force,
        api_base=api_base,
        target=target,
        use_etag=not dry_run,
        persist_state=not dry_run,
    )
    if check_res.status != "update_available" or check_res.release is None:
        return check_res, None

    with _PREPARE_LOCK:
        state = load_update_state()
        pending = state.get("pending_update")
        if (
            not dry_run
            and isinstance(pending, dict)
            and pending.get("tag_name") == check_res.release.tag_name
            and Path(str(pending.get("staged_dir") or "")).is_dir()
        ):
            prep_res = PrepareResult(
                ok=True,
                release=check_res.release,
                staged_dir=Path(pending["staged_dir"]),
                sha256=str(pending.get("sha256") or ""),
                dry_run=False,
                message=f"Actualización {check_res.release.tag_name} ya estaba preparada en staging.",
            )
            return check_res, prep_res

        prep_res = prepare_update(
            check_res.release,
            dry_run=dry_run,
            target=target,
            min_free_bytes=min_free_bytes,
        )
        return check_res, prep_res


def is_within_update_window(window_str: str | None, now: datetime | None = None) -> bool:
    """Comprueba la ventana horaria HH:MM-HH:MM. Si está vacía, devuelve True."""
    raw = (window_str or "").strip()
    if not raw:
        return True

    match = _WINDOW_RE.match(raw)
    if not match:
        get_update_logger().warning("AUTO_UPDATE_WINDOW inválida (%r); se pospone la actualización.", raw)
        return False

    h1, m1, h2, m2 = (int(x) for x in match.groups())
    if not (0 <= h1 <= 23 and 0 <= h2 <= 23 and 0 <= m1 <= 59 and 0 <= m2 <= 59):
        get_update_logger().warning("AUTO_UPDATE_WINDOW fuera de rango (%r); se pospone la actualización.", raw)
        return False

    current_dt = now or datetime.now()
    cur_min = current_dt.hour * 60 + current_dt.minute
    start_min = h1 * 60 + m1
    end_min = h2 * 60 + m2

    if start_min == end_min:
        return True
    if start_min < end_min:
        return start_min <= cur_min < end_min
    # Cruza medianoche (ej. 23:00-04:00)
    return cur_min >= start_min or cur_min < end_min


def get_valid_pending_update() -> dict | None:
    """Devuelve pending_update si existe en staging, es más nuevo y no falló antes."""
    state = load_update_state()
    pending = state.get("pending_update")
    if not isinstance(pending, dict):
        return None

    version = str(pending.get("version") or "")
    tag_name = str(pending.get("tag_name") or "")
    staged_dir = Path(str(pending.get("staged_dir") or ""))
    failed = set(state.get("failed_versions") or [])

    if not version or not tag_name or not staged_dir.is_dir():
        return None
    if version in failed or tag_name in failed:
        return None
    if not is_newer_version(version, config.APP_VERSION, allow_prerelease=config.AUTO_UPDATE_PRERELEASE):
        return None
    return pending
