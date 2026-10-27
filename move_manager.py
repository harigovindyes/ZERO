"""
move_manager.py - Handles the 'move' command for ZERO.

Introduced in v0.4.3:
  • Move uses the unified destination resolver like copy.
  • Follows the same Replace / Rename / Cancel conflict resolution.
  • Uses shutil.move() for atomic moves.
  • Updates search cache on success.
"""

import shutil
from pathlib import Path
from logger import logger
from search_engine import search_all, format_result_line, store_search_state, resolve_destination
from selection_manager import interactive_select
from app_launcher import refresh_applications


# ------------------------------------------------------------------ #
# Public entry-point                                                   #
# ------------------------------------------------------------------ #

def move_item(target_type: str, item_name: str, dest_name: str) -> None:
    """
    Main entry-point for the move command.

    Args:
        target_type: "file", "folder", or "any".
        item_name:   Name (or partial name) of the source item.
        dest_name:   Name (or partial name) of the destination folder.
    """
    if not item_name or not dest_name:
        print("Error: Both an item name and a destination are required.")
        print("Usage: move <item> to <destination>")
        print()
        return

    # ------------------------------------------------------------------ #
    # Step 1 — Resolve source                                             #
    # ------------------------------------------------------------------ #
    source_results = search_all(item_name, filter_type=target_type)

    if not source_results:
        print(f'Nothing matching "{item_name}" was found.')
        print()
        logger.warning(f"Move failed: no source match for '{item_name}'")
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
        logger.warning(f"Move failed: no destination folder found for '{dest_name}'")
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
    _do_move(source_item.path, dest_dir, dest_display)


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


def _do_move(source: Path, dest_dir: Path, dest_display: str) -> None:
    """
    Performs the actual move with conflict handling.

    Args:
        source:       Absolute Path of the file or folder to move.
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
        logger.error(f"Move failed: destination does not exist: '{dest_dir}'")
        return

    # ------------------------------------------------------------------ #
    # Pre-flight: source and destination cannot be the same path           #
    # ------------------------------------------------------------------ #
    if source.resolve() == target.resolve():
        print(f'Source and destination are the same: {dest_display}')
        print()
        logger.warning(f"Move skipped: source and target identical '{source}'")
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
        print(f"  2. Rename moved {kind}")
        print(f"  3. Cancel")
        print()

        while True:
            choice = input("Choose one (1, 2, or 3): ").strip()
            print()

            if choice == "1":
                # Replace: remove existing then move
                try:
                    if target.is_dir():
                        shutil.rmtree(target)
                    else:
                        target.unlink()
                except Exception as e:
                    print(f'Failed to remove existing "{source.name}". Error: {e}')
                    print()
                    logger.error(f"Move (replace) failed removing '{target}': {e}")
                    return
                break   # proceed to move below

            elif choice == "2":
                # Rename: pick an auto-incremented name
                target = _auto_rename(target)
                logger.info(f"Conflict rename: will move as '{target.name}'")
                break   # proceed to move with new target

            elif choice == "3":
                print("Operation cancelled.")
                print()
                return

            else:
                print("Please enter 1, 2, or 3.")
                print()

    # ------------------------------------------------------------------ #
    # Execute move                                                         #
    # ------------------------------------------------------------------ #
    try:
        shutil.move(str(source), str(target))
    except PermissionError as e:
        msg = f"Permission denied when moving '{source.name}'. Error: {e}"
        print(msg)
        print()
        logger.error(f"Move failed (permission): '{source}' → '{target}'. {e}")
        return
    except OSError as e:
        msg = f"Failed to move '{source.name}'. Error: {e}"
        print(msg)
        print()
        logger.error(f"Move failed (OS error): '{source}' → '{target}'. {e}")
        return

    # ------------------------------------------------------------------ #
    # Post-move verification & Cache Update                                #
    # ------------------------------------------------------------------ #
    if target.exists() and not source.exists():
        if is_folder:
            print(f'✓ Moved folder "{source.name}" to {dest_display}')
        else:
            print(f'✓ Moved "{source.name}" to {dest_display}')
            
        print()
        
        # Log successful move
        logger.info(f"MOVE\nSource:\n{source}\nDestination:\n{target}\nStatus:\nSuccess")
        
        # Update search index/cache after successful move
        refresh_applications()
    else:
        msg = f'Failed to move {kind} "{source.name}" to {dest_display}.'
        print(msg)
        print()
        logger.error(
            f"Move verification failed: source still exists or target absent. "
            f"'{source}' → '{target}'"
        )
