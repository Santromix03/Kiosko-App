import os
import sys
from pathlib import Path

from dotenv import load_dotenv

from core.version import get_app_version


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in ("1", "true", "yes", "si", "sí", "on")


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return max(minimum, int(raw.strip()))
    except ValueError:
        return default


def resolve_data_dir(base_dir: Path, frozen: bool) -> Path:
    """Directorio persistente (.env, cache/, tickets/, logs/) fuera de releases/."""
    override = os.getenv("KIOSKO_DATA_DIR", "").strip()
    if override:
        return Path(override).expanduser().resolve()
    if frozen and base_dir.parent.name == "releases":
        return base_dir.parent.parent
    return base_dir


FROZEN = getattr(sys, "frozen", False)
RESOURCE_DIR = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
BASE_DIR = Path(sys.executable).resolve().parent if FROZEN else Path(__file__).resolve().parent
DATA_DIR = resolve_data_dir(BASE_DIR, FROZEN)

_env_file = DATA_DIR / ".env"
if not _env_file.exists() and (BASE_DIR / ".env").exists():
    _env_file = BASE_DIR / ".env"
load_dotenv(_env_file)

APP_VERSION = get_app_version(RESOURCE_DIR)

SUPABASE_URL = os.getenv("SUPABASE_URL", "")
SUPABASE_ANON_KEY = os.getenv("SUPABASE_ANON_KEY", "")
NOMBRE_LOCAL = os.getenv("NOMBRE_LOCAL", "Mi Restaurante")
KIOSK_FULLSCREEN = os.getenv("KIOSK_FULLSCREEN", "").lower() in ("1", "true", "si", "yes")
CACHE_DIR = DATA_DIR / "cache"
TICKETS_DIR = DATA_DIR / "tickets"
LOGS_DIR = DATA_DIR / "logs"
STAGING_DIR = DATA_DIR / "staging"
RELEASES_DIR = DATA_DIR / "releases"

TICKET_WIDTH = _env_int("TICKET_WIDTH", 32, minimum=16)
PRINTER_MODE = os.getenv("PRINTER_MODE") or (
    "bluetooth" if os.getenv("PRINTER_MAC") else "console"
)

PRINTER_MAC = os.getenv("PRINTER_MAC", "")
PRINTER_CHANNEL = _env_int("PRINTER_CHANNEL", 0, minimum=0)   # 0 = probar del 1 al 10
PAPER_MM = _env_int("PAPER_MM", 58, minimum=32)
PAPER_PX = 576 if PAPER_MM >= 80 else 384                  # puntos de ancho de la impresora
TICKET_HEADER = [x.strip() for x in os.getenv("TICKET_HEADER", "").split("|") if x.strip()]

# Actualización automática
AUTO_UPDATE_ENABLED = _env_bool("AUTO_UPDATE_ENABLED", True)
AUTO_UPDATE_INTERVAL_HOURS = _env_int("AUTO_UPDATE_INTERVAL_HOURS", 6, minimum=1)
AUTO_UPDATE_WINDOW = os.getenv("AUTO_UPDATE_WINDOW", "").strip()
AUTO_UPDATE_IDLE_MINUTES = _env_int("AUTO_UPDATE_IDLE_MINUTES", 10, minimum=1)
AUTO_UPDATE_PRERELEASE = _env_bool("AUTO_UPDATE_PRERELEASE", False)
AUTO_UPDATE_REPO = os.getenv("AUTO_UPDATE_REPO", "Santromix03/Kiosko-App").strip() or "Santromix03/Kiosko-App"
AUTO_UPDATE_API_BASE = os.getenv("AUTO_UPDATE_API_BASE", "https://api.github.com").strip().rstrip("/") or "https://api.github.com"
