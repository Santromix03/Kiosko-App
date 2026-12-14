from dataclasses import dataclass
import os
from pathlib import Path
import platform
import re
import sys

_SEMVER_RE = re.compile(
    r"^[vV]?(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)"
    r"(?:-(?P<pre>[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?"
    r"(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?$"
)


def _pre_key(parts: tuple[int | str, ...]) -> tuple:
    # SemVer 2.0.0: sin pre-release > con pre-release; numérico < alfanumérico.
    if not parts:
        return (1, ())
    encoded = tuple((0, p) if isinstance(p, int) else (1, p) for p in parts)
    return (0, encoded)


@dataclass(frozen=True)
class SemVer:
    major: int
    minor: int
    patch: int
    prerelease: tuple[int | str, ...] = ()

    @property
    def is_prerelease(self) -> bool:
        return bool(self.prerelease)

    def _cmp_key(self) -> tuple:
        return (self.major, self.minor, self.patch, _pre_key(self.prerelease))

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp_key() < other._cmp_key()

    def __le__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp_key() <= other._cmp_key()

    def __gt__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp_key() > other._cmp_key()

    def __ge__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp_key() >= other._cmp_key()

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, SemVer):
            return NotImplemented
        return self._cmp_key() == other._cmp_key()

    def __str__(self) -> str:
        base = f"{self.major}.{self.minor}.{self.patch}"
        if self.prerelease:
            return f"{base}-{'.'.join(str(p) for p in self.prerelease)}"
        return base


def parse_semver(raw: str) -> SemVer:
    """Parsea una cadena SemVer (con o sin prefijo 'v'). Lanza ValueError si es inválida."""
    cleaned = (raw or "").strip()
    match = _SEMVER_RE.match(cleaned)
    if not match:
        raise ValueError(f"Versión SemVer inválida: {raw!r}")

    pre_raw = match.group("pre")
    pre_parts: list[int | str] = []
    if pre_raw:
        for token in pre_raw.split("."):
            if token.isdigit():
                pre_parts.append(int(token))
            else:
                pre_parts.append(token)

    return SemVer(
        major=int(match.group("major")),
        minor=int(match.group("minor")),
        patch=int(match.group("patch")),
        prerelease=tuple(pre_parts),
    )


def get_app_version(resource_dir: Path | None = None) -> str:
    """Devuelve la versión actual de la app (override -> build -> VERSION -> dev)."""
    override = os.getenv("KIOSKO_VERSION_OVERRIDE", "").strip()
    if override:
        return override.lstrip("vV")

    try:
        from core._build_version import APP_VERSION  # type: ignore
        if APP_VERSION:
            return str(APP_VERSION).strip().lstrip("vV")
    except ImportError:
        pass

    base = resource_dir or Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    version_file = base / "VERSION"
    if version_file.exists():
        text = version_file.read_text(encoding="utf-8").strip()
        if text:
            return text.lstrip("vV")

    return "0.0.0-dev"


def is_newer_version(candidate: str, current: str, allow_prerelease: bool = False) -> bool:
    """Devuelve True solo si candidate es SemVer válido, permitido y estrictamente mayor."""
    try:
        cand = parse_semver(candidate)
        curr = parse_semver(current)
    except ValueError:
        return False

    if cand.is_prerelease and not allow_prerelease:
        return False
    return cand > curr


def current_target() -> str:
    """Identificador de plataforma/arquitectura usado en los releases de GitHub."""
    machine = platform.machine().lower()
    if sys.platform.startswith("win"):
        return "windows-x64"
    if machine in ("aarch64", "arm64"):
        return "linux-arm64"
    return "linux-x64"


def expected_asset_name(tag_name: str, target: str | None = None) -> str:
    """Nombre esperado del paquete de release para la plataforma actual."""
    tgt = target or current_target()
    ext = "zip" if tgt.startswith("windows") else "tar.gz"
    return f"Kiosko-{tag_name}-{tgt}.{ext}"
