import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def configure_logging(directory: Path):
    directory.mkdir(parents=True, exist_ok=True)
    logger = logging.getLogger("rpg_platform")
    logger.setLevel(logging.INFO)
    # One application instance owns these handlers; remove previous factories'
    # handlers so tests/restarts don't duplicate output or retain file locks.
    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)
    handler = RotatingFileHandler(directory / "platform.log", maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logger.addHandler(handler)
    return logger

