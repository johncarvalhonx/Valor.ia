import logging
import os
from logging.handlers import RotatingFileHandler

from .config import BASE_DIR

LOG_DIR = os.path.join(BASE_DIR, "logs")
LOG_FILE = os.path.join(LOG_DIR, "app.log")
_CONFIGURED = False


def configure_logging(level=None):
    """Configure application-wide logging with a rotating file handler."""
    global _CONFIGURED
    if _CONFIGURED:
        return logging.getLogger("voice_finance")

    os.makedirs(LOG_DIR, exist_ok=True)
    logger = logging.getLogger("voice_finance")
    logger.setLevel(level or logging.INFO)
    # O console é roteado pelo bus de eventos (app.console_events).
    # Mantemos apenas o arquivo de log persistente para diagnóstico.
    logger.propagate = False

    formatter = logging.Formatter(
        "%(asctime)s | %(levelname)s | %(name)s | %(message)s"
    )

    file_handler = RotatingFileHandler(
        LOG_FILE, maxBytes=512 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    _CONFIGURED = True
    return logger


# Configure logging as soon as the package is imported.
configure_logging()
