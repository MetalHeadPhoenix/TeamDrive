"""Central audit log for file transfers."""

import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path

from fastapi import Request

from src.config import get_log_directory

MAX_LOG_BYTES = 5 * 1024 * 1024
LOG_BACKUP_COUNT = 3


def _get_audit_logger() -> logging.Logger:
    """Return the shared rotating audit logger."""
    logger = logging.getLogger("file_manager.audit")
    if logger.handlers:
        return logger

    log_path = get_log_directory() / "activity.log"
    handler = RotatingFileHandler(
        log_path,
        maxBytes=MAX_LOG_BYTES,
        backupCount=LOG_BACKUP_COUNT,
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    logger.propagate = False
    return logger


def log_file_transfer(request: Request, username: str, action: str, file_path: Path) -> None:
    """Record a successful upload or download without logging unsafe newlines."""
    client = request.client.host if request.client else "unknown"
    safe_path = str(file_path).replace("\r", "_").replace("\n", "_")
    _get_audit_logger().info(
        "user=%s | action=%s | file=%s | client=%s",
        username.replace("\r", "_").replace("\n", "_"),
        action,
        safe_path,
        client,
    )
