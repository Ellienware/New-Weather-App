from __future__ import annotations

import logging
import os
from collections.abc import Mapping
from logging.handlers import RotatingFileHandler

LOGGER = "weather_dashboard"
FORMAT = "%(asctime)s %(levelname)-7s %(name)s: %(message)s"
_MARK = "_weather_dashboard_handler"


def _flag(value: str | None) -> bool:
    return (value or "").strip().lower() not in ("", "0", "false", "no", "off")


def configure(env: Mapping[str, str] | None = None) -> logging.Logger:
    env = os.environ if env is None else env
    debug = _flag(env.get("WEATHER_DEBUG"))
    log_file = (env.get("WEATHER_LOG_FILE") or "").strip()

    logger = logging.getLogger(LOGGER)
    for handler in [h for h in logger.handlers if getattr(h, _MARK, False)]:
        logger.removeHandler(handler)
        handler.close()

    formatter = logging.Formatter(FORMAT)
    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if debug else logging.WARNING)
    handlers: list[logging.Handler] = [console]
    if log_file:
        file_handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8")
        file_handler.setLevel(logging.DEBUG if debug else logging.INFO)
        handlers.append(file_handler)

    for handler in handlers:
        handler.setFormatter(formatter)
        setattr(handler, _MARK, True)
        logger.addHandler(handler)
    logger.setLevel(min(h.level for h in handlers))
    logger.propagate = False 
    return logger
