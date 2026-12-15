"""Cleanup for installers that Lumina downloads into the system temp folder."""

from __future__ import annotations

import re
import tempfile
import time
from pathlib import Path

DOWNLOAD_PREFIX = "Lumina-Update-"


def temporary_installer(value: str) -> Path | None:
    path = Path(value)
    if path.is_absolute() and re.fullmatch(r"Lumina-Update-[\w-]+\.exe", path.name):
        try:
            if path.parent.resolve() == Path(tempfile.gettempdir()).resolve():
                return path
        except (OSError, RuntimeError):
            pass
    return None


def remove_after_setup(value: str, timeout: float = 30.0) -> bool:
    """Wait for Windows to release the running installer before removing it."""
    path = temporary_installer(value)
    if path is None:
        return False
    deadline = time.monotonic() + timeout
    while True:
        try:
            path.unlink(missing_ok=True)
            return True
        except PermissionError:
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.25)
        except OSError:
            return False
