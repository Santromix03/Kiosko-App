import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

import config

_LOGGER_NAME = "kiosko.updater"


def get_update_logger() -> logging.Logger:
    """Logger rotativo en DATA_DIR/logs/updater.log (discreto para el admin)."""
    logger = logging.getLogger(_LOGGER_NAME)
    target_path = (config.LOGS_DIR / "updater.log").resolve()

    for h in list(logger.handlers):
        if isinstance(h, RotatingFileHandler) and Path(h.baseFilename).resolve() == target_path:
            return logger
        logger.removeHandler(h)
        h.close()

    logger.setLevel(logging.INFO)
    logger.propagate = False

    config.LOGS_DIR.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        target_path,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return logger


def close_update_logger() -> None:
    """Cierra handlers activos del logger (útil en pruebas o antes de reiniciar)."""
    logger = logging.getLogger(_LOGGER_NAME)
    for h in list(logger.handlers):
        logger.removeHandler(h)
        h.close()
