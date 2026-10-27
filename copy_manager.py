"""
copy_manager.py - Handles the 'copy' command for ZERO.

Updated in v0.4.3:
  • Destination folder is resolved via the unified resolve_destination() function,
    which checks both Windows system folders and the indexed folder search.
  • Conflict detection: when the destination already contains an item with
    the same name the user is offered Replace / Rename / Cancel.
"""

import shutil
from pathlib import Path
from logger import logger
from search_engine import search_all, format_result_line, store_search_state, resolve_destination
from selection_manager import interactive_select


# ------------------------------------------------------------------ #
# Public entry-point                                                   #
# ------------------------------------------------------------------ #

def copy_item(target_type: str, item_name: str, dest_name: str) -> None:
    """
    Main entry-point for the copy command.

    Args:
        target_type: "file", "folder", or "any".
        item_name:   Name (or partial name) of the source item.
        dest_name:   Name (or partial name) of the destination folder.
    """
    if not item_name or not dest_name:
        print("Error: Both an item name and a destination are required.")
        print("Usage: copy <item> to <destination>")
        print()
        return

    # ------------------------------------------------------------------ #
    # Step 1 — Resolve source                                             #
    # ------------------------------------------------------------------ #
    source_results = search_all(item_name, filter_type=target_type)

    if not source_results:
        print(f'Nothing matching "{item_name}" was found.')
        print()
        logger.warning(f"Copy failed: no source match for '{item_name}'")
        return

    if len(source_results) == 1:
        source_item = source_results[0]
    else:
        store_search_state(source_results)
        source_item = interactive_select(
            source_results,
            lambda item, idx: format_result_line(item, idx),
            "I found multiple source matches:"
        )
        if not source_item:
            return

    # ------------------------------------------------------------------ #
    # Step 2 — Resolve destination (unified folder search)                #
    # ------------------------------------------------------------------ #
    dest_results = resolve_destination(dest_name)

    if not dest_results:
        print(f'No folder named "{dest_name}" was found.')
        print()
        logger.warning(f"Copy failed: no destination folder found for '{dest_name}'")
        return

    if len(dest_results) == 1:
        dest_item = dest_results[0]
    else:
        store_search_state(dest_results)
        dest_item = interactive_select(
            dest_results,
            lambda item, idx: format_result_line(item, idx),
            "Multiple destination folders found:"
        )
        if not dest_item:
            return

    dest_dir  = dest_item.path
    if getattr(dest_item, "is_system", False):
        dest_display = f"{dest_item.path.name} [System]"
    else:
        dest_display = str(dest_dir.relative_to(Path.home())) if dest_dir.is_relative_to(Path.home()) else str(dest_dir)

    # ------------------------------------------------------------------ #
    # Step 3 — Conflict detection → Replace / Rename / Cancel             #
    # ------------------------------------------------------------------ #
    _do_copy(source_item.path, dest_dir, dest_display)


# ------------------------------------------------------------------ #
# Internal helpers                                                     #
# ------------------------------------------------------------------ #

def _auto_rename(target: Path) -> Path:
    """
    Returns a non-conflicting path by appending Windows-style ' (N)' suffix.

    Examples:
        Games       → Games (1) → Games (2) …
        notes.txt   → notes (1).txt → notes (2).txt …
    """
    parent = target.parent
    stem   = target.stem
    suffix = target.suffix      # '' for folders or extension-less files

    n = 1
    while True:
        candidate = parent / f"{stem} ({n}){suffix}"
        if not candidate.exists():
            return candidate
        n += 1


def _do_copy(source: Path, dest_dir: Path, dest_display: str) -> None:
    """
    Performs the actual copy with conflict handling.

    Args:
        source:       Absolute Path of the file or folder to copy.
        dest_dir:     Absolute Path of the destination directory.
        dest_display: Human-readable destination label for messages.
    """
    is_folder = source.is_dir()
    kind      = "folder" if is_folder else "file"
    target    = dest_dir / source.name

    # ------------------------------------------------------------------ #
    # Pre-flight: destination directory must exist                         #
    # ------------------------------------------------------------------ #
    if not dest_dir.exists():
        print(f'Destination folder "{dest_display}" does not exist.')
        print()
        logger.error(f"Copy failed: destination does not exist: '{dest_dir}'")
        return

    # ------------------------------------------------------------------ #
    # Conflict detection                                                   #
    # ------------------------------------------------------------------ #
    if target.exists():
        print(f'A {kind} named "{source.name}" already exists in:')
        print(f'  {dest_display}')
        print()
        print(f"Choose an action:")
        print(f"  1. Replace existing")
        print(f"  2. Rename copied {kind}")
        print(f"  3. Cancel")
        print()

        while True:
            choice = input("Choose one (1, 2, or 3): ").strip()
            print()

            if choice == "1":
                # Replace: remove existing then copy
                try:
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                except Exception as e:
                    print(f'Failed to remove existing "{source.name}". Error: {e}')
                    print()
                    logger.error(f"Copy (replace) failed removing '{target}': {e}")
                    return
                break   # proceed to copy below

            elif choice == "2":
                # Rename: pick an auto-incremented name
                target = _auto_rename(target)
                logger.info(f"Conflict rename: will copy as '{target.name}'")
                break   # proceed to copy with new target

            elif choice == "3":
                print("Operation cancelled.")
                print()
                return

            else:
                print("Please enter 1, 2, or 3.")
                print()

    # ------------------------------------------------------------------ #
    # Execute copy                                                         #
    # ------------------------------------------------------------------ #
    try:
        if is_folder:
            shutil.copytree(source, target)
        else:
            shutil.copy2(source, target)
    except PermissionError as e:
        msg = f"Permission denied when copying '{source.name}'. Error: {e}"
        print(msg)
        print()
        logger.error(f"Copy failed (permission): '{source}' → '{target}'. {e}")
        return
    except OSError as e:
        msg = f"Failed to copy '{source.name}'. Error: {e}"
        print(msg)
        print()
        logger.error(f"Copy failed (OS error): '{source}' → '{target}'. {e}")
        return

    # ------------------------------------------------------------------ #
    # Post-copy verification                                               #
    # ------------------------------------------------------------------ #
    if target.exists():
        if is_folder:
            print(f'✓ Copied folder "{source.name}" to {dest_display}')
            logger.info(f"Copied folder: '{source}' → '{target}'")
        else:
            print(f'✓ Copied "{source.name}" to {dest_display}')
            logger.info(f"Copied file: '{source}' → '{target}'")
    else:
        msg = f'Failed to copy {kind} "{source.name}" to {dest_display}.'
        print(msg)
        logger.error(
            f"Copy verification failed: target absent after copy. "
            f"'{source}' → '{target}'"
        )
    print()
