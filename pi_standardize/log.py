"""Logging setup for the pi-standardize command line tool."""

import logging
from pathlib import Path

LOGGER_NAME = "pi_standardize"
LOG_PATH = Path("logs") / "pi_standardize.log"

# Level between INFO and WARNING for per-document summaries.
REPORT = 25
logging.addLevelName(REPORT, "REPORT")
logging.addLevelName(logging.WARNING, "WARN")


def setup_logging(verbose: bool = False, log_path: Path = LOG_PATH) -> logging.Logger:
    """Configure the package logger with a file handler and a console handler."""
    logger = logging.getLogger(LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()
    logger.propagate = False

    log_path.parent.mkdir(parents=True, exist_ok=True)
    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%dT%H:%M:%S"))
    logger.addHandler(file_handler)

    console = logging.StreamHandler()
    console.setLevel(logging.DEBUG if verbose else REPORT)
    console.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
    logger.addHandler(console)
    return logger


def get_logger() -> logging.Logger:
    """Return the package logger (configure it first with setup_logging)."""
    return logging.getLogger(LOGGER_NAME)
