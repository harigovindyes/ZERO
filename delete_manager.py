"""
delete_manager.py - Handles the 'delete' command for ZERO.

Introduced in v0.4.4:
  • Uses the same source-resolution workflow as copy/move.
  • Supports Recycle Bin (default) via Windows API.
  • Supports permanent deletion with a warning prompt.
  • Updates search cache on success.
"""

import os
import shutil
import ctypes
from pathlib import Path
from logger import logger
from search_engine import search_all, format_result_line, store_search_state
from selection_manager import interactive_select
from app_launcher import refresh_applications


# ------------------------------------------------------------------ #
# Windows Recycle Bin API                                              #
# ------------------------------------------------------------------ #

# SHFileOperationW constants
FO_DELETE = 3
FOF_ALLOWUNDO = 0x0040
FOF_NOCONFIRMATION = 0x0010
FOF_SILENT = 0x0004
FOF_NOERRORUI = 0x0400


class _SHFILEOPSTRUCTW(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("wFunc", ctypes.c_uint),
        ("pFrom", ctypes.c_wchar_p),
        ("pTo", ctypes.c_wchar_p),
        ("fFlags", ctypes.c_uint),
        ("fAnyOperationsAborted", ctypes.c_bool),
        ("hNameMappings", ctypes.c_void_p),
        ("lpszProgressTitle", ctypes.c_wchar_p),
    ]


def _send_to_recycle_bin(path: Path) -> bool:
    """
    Moves a file or folder to the Windows Recycle Bin using the native
    SHFileOperationW API. Returns True on success.
    """
    # SHFileOperation requires double-null-terminated string
    source = str(path) + "\0"
    opts = _SHFILEOPSTRUCTW(
        hwnd=None,
        wFunc=FO_DELETE,
        pFrom=source,
        pTo=None,
        fFlags=FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_NOERRORUI | FOF_SILENT,
        fAnyOperationsAborted=False,
        hNameMappings=None,
        lpszProgressTitle=None,
    )
    result = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(opts))
    if result != 0:
        logger.error(f"SHFileOperationW failed with code {result} for '{path}'")
        return False
    # SHFileOperation may succeed but report abort
    if opts.fAnyOperationsAborted:
        logger.warning(f"Recycle Bin operation aborted by user/system for '{path}'")
        return False
    return True


# ------------------------------------------------------------------ #
# Public entry-point                                                   #
# ------------------------------------------------------------------ #

def delete_item(target_type: str, target: str) -> None:
    """
    Main entry-point for the delete command.

    Args:
        target_type: "file", "folder", or "any".
        target:      Name (or partial name) of the item to delete.
    """
    if not target:
        print("Error: No item name provided.")
        print("Usage: delete [folder] <item>")
        print()
        return

    # ------------------------------------------------------------------ #
    # Step 1 — Resolve source                                             #
    # ------------------------------------------------------------------ #
    source_results = search_all(target, filter_type=target_type)

    if not source_results:
        print(f'Nothing matching "{target}" was found.')
        print()
        logger.warning(f"Delete failed: no source match for '{target}'")
        return

    if len(source_results) == 1:
        source_item = source_results[0]
    else:
        store_search_state(source_results)
        source_item = interactive_select(
            source_results,
            lambda item, idx: format_result_line(item, idx),
            "I found multiple matches:"
        )
        if not source_item:
            return

    source_path = source_item.path
    is_folder = source_item.is_dir
    kind = "folder" if is_folder else "file"
    name = source_path.name

    # ------------------------------------------------------------------ #
    # Step 2 — Present delete options                                     #
    # ------------------------------------------------------------------ #
    if is_folder:
        print(f'Delete folder "{name}" and all its contents?')
    else:
        print(f'Delete "{name}"?')
    print()
    print(f"🗑  1. Move to Recycle Bin (Recommended)")
    print(f"⚠  2. Permanently Delete")
    print(f"❌  3. Cancel")
    print()

    while True:
        choice = input("Choose: ").strip()
        print()

        if choice == "1":
            _recycle(source_path, name, kind)
            return

        elif choice == "2":
            if is_folder:
                print("Warning!")
                print()
                print(f'Folder "{name}" and ALL of its contents')
                print("will be permanently deleted.")
            else:
                print("Warning!")
                print()
                print(f'"{name}" will be permanently deleted.')
            print()
            print("This action cannot be undone.")
            print()
            print("Continue? (y/n):", end=" ")

            confirm = input().strip().lower()
            print()

            if confirm in ("y", "yes"):
                _permanently_delete(source_path, name, kind)
            else:
                print("Operation cancelled.")
                print()
            return

        elif choice == "3":
            print("Operation cancelled.")
            print()
            return

        else:
            print("Please enter 1, 2, or 3.")
            print()


# ------------------------------------------------------------------ #
# Internal helpers                                                     #
# ------------------------------------------------------------------ #

def _recycle(source_path: Path, name: str, kind: str) -> None:
    """Moves the item to the Windows Recycle Bin."""
    try:
        success = _send_to_recycle_bin(source_path)

        if success:
            if kind == "folder":
                print(f'✓ Moved folder "{name}" to the Recycle Bin.')
            else:
                print(f'✓ Moved "{name}" to the Recycle Bin.')

            print()

            log_payload = (
                f"DELETE\n"
                f"Source:\n{source_path}\n"
                f"Delete Type:\nRecycle Bin\n"
                f"Status:\nSuccess"
            )
            logger.info(log_payload)

            # Update search index/cache
            refresh_applications()
        else:
            print(f'The file is currently in use and couldn\'t be deleted.')
            print()
            logger.error(f"Delete (recycle) failed for '{source_path}'")
    except Exception as e:
        print(f'Windows prevented this item from being deleted.')
        print()
        logger.error(
            f"Delete (recycle) error for '{source_path}': {e}\n"
            f"Traceback:\n{__import__('traceback').format_exc()}"
        )


def _permanently_delete(source_path: Path, name: str, kind: str) -> None:
    """Permanently deletes a file or folder with verification."""
    try:
        if source_path.is_dir():
            shutil.rmtree(source_path)
        else:
            source_path.unlink()

        # Verify deletion
        if not source_path.exists():
            if kind == "folder":
                print(f'✓ Permanently deleted folder "{name}"')
            else:
                print(f'✓ Permanently deleted "{name}"')

            print()

            log_payload = (
                f"DELETE\n"
                f"Source:\n{source_path}\n"
                f"Delete Type:\nPermanent\n"
                f"Status:\nSuccess"
            )
            logger.info(log_payload)

            # Update search index/cache
            refresh_applications()
        else:
            print(f'Windows prevented this item from being deleted.')
            print()
            logger.error(f"Delete (permanent) verification failed for '{source_path}'")
    except Exception as e:
        print(f'Windows prevented this item from being deleted.')
        print()
        logger.error(
            f"Delete (permanent) error for '{source_path}': {e}\n"
            f"Traceback:\n{__import__('traceback').format_exc()}"
        )