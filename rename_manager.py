import os
from pathlib import Path
from logger import logger
from search_engine import search_all, display_results, MAX_DISPLAY, store_search_state, format_result_line
from selection_manager import interactive_select


def _resolve_new_name(old_path: Path, new_name: str) -> str:
    """
    Returns the final new name to use when renaming a file.

    Rules:
      - If the item is a folder, use new_name as-is.
      - If the item is a file and new_name has NO extension, keep the
        original extension.
      - If new_name explicitly provides an extension, honour it.
    """
    if old_path.is_dir():
        return new_name

    # It's a file
    new_path_obj = Path(new_name)
    if new_path_obj.suffix:
        # User supplied an explicit extension → use it
        return new_name
    else:
        # Preserve the original extension
        return new_name + old_path.suffix


def rename_item(target_type: str, old_name: str, new_name: str) -> None:
    """
    Main entry-point for the rename command.

    Searches for `old_name` among files or folders (depending on target_type)
    using the search engine, then renames the chosen item to `new_name`.

    Args:
        target_type: "file", "folder", or "any".
        old_name: The name (or partial name) of the item to rename.
        new_name: The desired new name.
    """
    if not old_name or not new_name:
        print("Error: Both an old name and a new name are required.")
        print('Usage: rename <old_name> to <new_name>')
        print()
        return

    # ------------------------------------------------------------------ #
    # 1. Search — unified ranked search                                    #
    # ------------------------------------------------------------------ #
    results = search_all(old_name, filter_type=target_type)

    all_matches = results  # already ranked by the search engine

    # ------------------------------------------------------------------ #
    # 2. Handle zero matches                                               #
    # ------------------------------------------------------------------ #
    if not all_matches:
        print(f'Nothing matching "{old_name}" was found.')
        print()
        logger.warning(f"Rename failed: no match found for '{old_name}'")
        return

    # ------------------------------------------------------------------ #
    # 3. Single match — rename immediately                                 #
    # ------------------------------------------------------------------ #
    if len(all_matches) == 1:
        _do_rename(all_matches[0].path, new_name)
        return

    # ------------------------------------------------------------------ #
    # 4. Multiple matches — let the user pick one                          #
    # ------------------------------------------------------------------ #
    store_search_state(all_matches)
    selected = interactive_select(
        all_matches,
        lambda item, idx: format_result_line(item, idx)
    )
    if not selected:
        return

    _do_rename(selected.path, new_name)


def _do_rename(old_path: Path, new_name: str) -> None:
    """
    Performs the actual rename operation after a target has been chosen.

    Args:
        old_path: The absolute Path of the item to rename.
        new_name: The desired new name (may or may not include extension).
    """
    is_folder = old_path.is_dir()
    final_new_name = _resolve_new_name(old_path, new_name)
    new_path = old_path.parent / final_new_name

    # ------------------------------------------------------------------ #
    # Conflict check — do NOT overwrite an existing item                   #
    # ------------------------------------------------------------------ #
    if new_path.exists():
        print(f'An item named "{final_new_name}" already exists.')
        print()
        logger.warning(
            f"Rename aborted: '{new_path}' already exists "
            f"(attempted rename of '{old_path}')"
        )
        return

    # ------------------------------------------------------------------ #
    # Execute rename                                                        #
    # ------------------------------------------------------------------ #
    try:
        old_path.rename(new_path)

        if is_folder:
            print(f'✓ Renamed folder "{old_path.name}" to "{final_new_name}"')
            logger.info(
                f"Renamed folder: '{old_path}' → '{new_path}'"
            )
        else:
            print(f'✓ Renamed "{old_path.name}" to "{final_new_name}"')
            logger.info(
                f"Renamed file: '{old_path}' → '{new_path}'"
            )
        print()

    except PermissionError as e:
        msg = f"Permission denied when renaming '{old_path.name}'. Error: {e}"
        print(msg)
        print()
        logger.error(f"Rename failed (permission): '{old_path}' → '{new_path}'. {e}")
    except OSError as e:
        msg = f"Failed to rename '{old_path.name}'. Error: {e}"
        print(msg)
        print()
        logger.error(f"Rename failed (OS error): '{old_path}' → '{new_path}'. {e}")
