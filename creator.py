"""
creator.py — File and folder creation logic for ZERO.

All items are created on the user's Desktop by default.
"""

from pathlib import Path
from logger import logger

# Default creation location
_DESKTOP = Path.home() / "Desktop"


def _resolve_desktop() -> Path:
    """
    Returns the active Desktop path, preferring the OneDrive-redirected
    Desktop when it exists (mirrors the convention used across the project).
    """
    onedrive_desktop = Path.home() / "OneDrive" / "Desktop"
    if onedrive_desktop.exists():
        return onedrive_desktop
    return _DESKTOP


def create_file(name: str) -> tuple[bool, str]:
    """
    Creates a file on the Desktop.

    - If *name* has no extension, '.txt' is appended automatically.
    - Will not overwrite an existing file.

    Returns:
        (success: bool, message: str)
    """
    name = name.strip()
    if not name:
        return False, "No file name provided."

    # Reject names with path separators to prevent directory traversal
    if any(c in name for c in r"/\:"):
        return False, f'Invalid file name: "{name}".'

    # Append default extension when none is given
    path = Path(name)
    if not path.suffix:
        name = name + ".txt"
        path = Path(name)

    desktop = _resolve_desktop()
    target = desktop / path.name

    if target.exists():
        logger.warning(f"Create file skipped — already exists: {target}")
        return False, f'File "{path.name}" already exists.'

    try:
        target.touch()
        logger.info(f"Created file: {target}")
        return True, f'✓ Created file "{path.name}"'
    except Exception as e:
        logger.error(f"Failed to create file '{target}': {e}")
        return False, f'Failed to create file "{path.name}". Error: {e}'


def create_folder(name: str) -> tuple[bool, str]:
    """
    Creates a folder on the Desktop.

    - Will not overwrite an existing folder.

    Returns:
        (success: bool, message: str)
    """
    name = name.strip()
    if not name:
        return False, "No folder name provided."

    # Reject names with path separators
    if any(c in name for c in r"/\:"):
        return False, f'Invalid folder name: "{name}".'

    desktop = _resolve_desktop()
    target = desktop / name

    if target.exists():
        logger.warning(f"Create folder skipped — already exists: {target}")
        return False, f'Folder "{name}" already exists.'

    try:
        target.mkdir(parents=False, exist_ok=False)
        logger.info(f"Created folder: {target}")
        return True, f'✓ Created folder "{name}"'
    except Exception as e:
        logger.error(f"Failed to create folder '{target}': {e}")
        return False, f'Failed to create folder "{name}". Error: {e}'
