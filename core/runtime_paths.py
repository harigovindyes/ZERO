"""Centralized source/frozen resource and per-user data paths for ZERO."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import warnings
from pathlib import Path


def project_root() -> Path:
    """Return the source-project root or the PyInstaller bundle directory."""
    frozen = getattr(sys, "_MEIPASS", None)
    if frozen:
        return Path(frozen).resolve()
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    """Resolve a bundled asset or documentation path in source and frozen modes."""
    return project_root().joinpath(*parts)


def appdata_dir() -> Path:
    """Return ZERO's local per-user application directory."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    directory = Path(base) / "ZERO"
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return directory


def migrate_legacy_user_data() -> None:
    """Copy legacy Roaming config and memory into LocalAppData without overwrites."""
    old_base = os.environ.get("APPDATA")
    if not old_base:
        old_base = str(Path.home() / "AppData" / "Roaming")
    legacy = Path(old_base) / "ZERO"
    current = appdata_dir()
    if legacy.resolve() == current.resolve() or not legacy.is_dir():
        return

    candidates = [legacy / "config.json"]
    legacy_memory = legacy / "memory"
    if legacy_memory.is_dir():
        candidates.extend(path for path in legacy_memory.rglob("*") if path.is_file())

    for source in candidates:
        relative = source.relative_to(legacy)
        destination = current / relative
        if destination.exists():
            continue
        try:
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, destination)
        except OSError as exc:
            warnings.warn(
                f"ZERO could not migrate legacy user data {source} to {destination}: {exc}",
                RuntimeWarning,
                stacklevel=2,
            )


def localappdata_dir() -> Path:
    """Return the Windows LocalAppData ZERO directory."""
    base = os.environ.get("LOCALAPPDATA")
    if not base:
        base = str(Path.home() / "AppData" / "Local")
    directory = Path(base) / "ZERO"
    try:
        directory.mkdir(parents=True, exist_ok=True)
    except OSError:
        pass
    return directory


def log_dir() -> Path:
    """Return a writable log directory, falling back to a user temp cache."""
    preferred = localappdata_dir() / "logs"
    try:
        preferred.mkdir(parents=True, exist_ok=True)
        probe = preferred / ".zero-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        return preferred
    except OSError:
        fallback = Path(tempfile.gettempdir()) / "ZERO" / "logs"
        try:
            fallback.mkdir(parents=True, exist_ok=True)
            return fallback
        except OSError:
            return preferred
