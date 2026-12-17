import os
import subprocess
import webbrowser
from pathlib import Path
from terminal import clear_screen
from logger import logger
from file_search import search_user_directories
from folder_search import search_user_folders
from search_engine import search_all, display_results, format_result_line, MAX_DISPLAY, store_search_state, SearchResult
from selection_manager import interactive_select
from creator import create_file, create_folder
from app_launcher import search_applications, refresh_applications
from window_manager import focus_existing_app, wait_and_maximize_new_window
from rename_manager import rename_item
from copy_manager import copy_item
from move_manager import move_item
from delete_manager import delete_item

def _launch_path(path_obj: Path):
    """
    Reliably open a file or folder using its default Windows association.
    Uses 'explorer' to bypass os.startfile() silent failures when 
    the default handler is a modern UWP app (Photos, Media Player, Edge).
    """
    path_str = str(path_obj.absolute())
    subprocess.Popen(f'explorer "{path_str}"', shell=True)


def help_command():
    """Opens the ZERO documentation in the default browser."""
    print("Opening ZERO Help...")
    print()
    from core.runtime_paths import resource_path
    docs_path = resource_path("docs", "index.html")
    if docs_path.exists():
        try:
            webbrowser.open(docs_path.absolute().as_uri())
        except Exception as e:
            print(f"Could not open the help documentation. Error: {e}")
            print()
            logger.error(f"Failed to open help documentation: {e}")
    else:
        print("Help documentation not found. Expected at:")
        print(f"  {docs_path}")
        print()
        logger.error(f"Help documentation not found at: {docs_path}")

def about_command():
    """Displays information about the ZERO Assistant."""
    import sys
    import platform
    from version import VERSION
    
    print("-" * 40)
    print("ZERO Desktop Assistant")
    print()
    print(f"Version : {VERSION}")
    print("Status  : Stable")
    print(f"Platform: {platform.system()} {platform.release()}")
    print(f"Python  : {sys.version.split()[0]}")
    print()
    print("Command your desktop.")
    print()
    print('Type "help" to open the documentation.')
    print("-" * 40)
    print()

def clear_command():
    """Clears the terminal screen."""
    clear_screen()

def exit_command():
    """Signals the assistant to exit and prints goodbye."""
    print("Goodbye!")

def refresh_apps_command():
    """Manually rebuilds the application index."""
    print("Rebuilding application index. This may take a moment...")
    count = refresh_applications()
    print(f"✓ Application index rebuilt! Found {count} unique applications.")
    print()


def show_more_command():
    """Displays the next batch of search results."""
    from search_engine import show_more_results
    show_more_results()


def create_file_command(name: str):
    """Creates a new file on the Desktop."""
    if not name:
        print("Error: No file name provided.")
        print('Usage: create file <name>')
        print()
        return
    success, message = create_file(name)
    print(message)
    print()


def create_folder_command(name: str):
    """Creates a new folder on the Desktop."""
    if not name:
        print("Error: No folder name provided.")
        print('Usage: create folder <name>')
        print()
        return
    success, message = create_folder(name)
    print(message)
    print()


def rename_command(target_type: str, old_name: str, new_name: str):
    """Renames a file or folder found via the standard user-directory search."""
    rename_item(target_type, old_name, new_name)


def copy_command(target_type: str, item_name: str, dest_name: str):
    """Copies a file or folder to a named destination directory."""
    copy_item(target_type, item_name, dest_name)


def move_command(target_type: str, item_name: str, dest_name: str):
    """Moves a file or folder to a named destination directory."""
    move_item(target_type, item_name, dest_name)


def delete_command(target_type: str, target: str):
    """Deletes a file or folder via the delete manager."""
    delete_item(target_type, target)


def find_command(args: dict):
    """
    Searches for files, folders, and applications matching the query and
    displays all results in relevance order.  Never opens or modifies anything.

    Args:
        args: dict with keys:
            query           – the search term
            target_type     – "file", "folder", "app", or "any" (default)
            allowed_extensions – optional list of extensions to restrict search
    """
    query = args.get("query", "").strip()
    target_type = args.get("target_type", "any")
    allowed_extensions = args.get("allowed_extensions")

    if not query:
        print("Error: No search query provided.")
        print('Usage: find <query>')
        print()
        return

    # ------------------------------------------------------------------ #
    # 1. Application search                                               #
    # ------------------------------------------------------------------ #
    app_matches: list[dict] = []
    if target_type in ("any", "app") and not allowed_extensions:
        app_matches = search_applications(query)

    # ------------------------------------------------------------------ #
    # 2. File / folder search via the shared Smart Search engine          #
    # ------------------------------------------------------------------ #
    fs_results: list[SearchResult] = []
    if target_type != "app":
        fs_results = search_all(query, filter_type=target_type, allowed_extensions=allowed_extensions)

    # ------------------------------------------------------------------ #
    # 3. Nothing found                                                    #
    # ------------------------------------------------------------------ #
    if not app_matches and not fs_results:
        print(f'No results found for "{query}".')
        print()
        logger.info(f"find: no results for '{query}'")
        return

    logger.info(f"find: '{query}' — {len(app_matches)} app(s), {len(fs_results)} file/folder(s)")

    # ------------------------------------------------------------------ #
    # 4. Display applications                                             #
    # ------------------------------------------------------------------ #
    if app_matches:
        print(f'Applications matching "{query}":')
        print()
        for idx, app in enumerate(app_matches, 1):
            print(f"  {idx}. 🚀 {app['display_name']}")
        print()

    # ------------------------------------------------------------------ #
    # 5. Display files & folders via shared display_results()             #
    # ------------------------------------------------------------------ #
    if fs_results:
        label = f'Files and folders matching "{query}":'
        if target_type == "folder":
            label = f'Folders matching "{query}":'
        elif target_type == "file" or allowed_extensions:
            label = f'Files matching "{query}":'
        display_results(fs_results, prompt_label=label)


def info_command(args: dict):
    """
    Displays detailed information about a file, folder, or application.
    Read-only command.
    """
    import os
    import datetime
    from pathlib import Path

    query = args.get("query", "").strip()
    target_type = args.get("target_type", "any")
    allowed_extensions = args.get("allowed_extensions")

    if not query:
        print("Error: No search query provided.")
        print('Usage: info <query>')
        print()
        return

    # Application search
    app_matches: list[dict] = []
    if target_type in ("any", "app") and not allowed_extensions:
        app_matches = search_applications(query)

    # File / folder search via Smart Search
    fs_results: list[SearchResult] = []
    if target_type != "app":
        fs_results = search_all(query, filter_type=target_type, allowed_extensions=allowed_extensions)

    # Nothing found
    if not app_matches and not fs_results:
        print(f'No matching items found for "{query}".')
        print()
        logger.info(f"info: no results for '{query}'")
        return

    # Merge candidates
    combined: list = []
    for app in app_matches:
        combined.append(("app", app))
    for sr in fs_results:
        combined.append(("fs", sr))

    # Single match
    if len(combined) == 1:
        _display_info(combined[0])
        return

    # Multiple matches - Interactive Select
    user_home = Path.home()
    def _format_combined(item, idx):
        kind, obj = item
        if kind == "app":
            return f"  {idx}. 🚀 {obj['display_name']}"
        return format_result_line(obj, idx, user_home)

    store_search_state([item[1] for item in combined if item[0] == "fs"])

    selected = interactive_select(
        combined,
        _format_combined,
        f'Multiple matches for "{query}":'
    )
    if not selected:
        return

    _display_info(selected)

def _format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} Bytes"
    elif size_bytes < 1024 ** 2:
        return f"{size_bytes / 1024:.2f} KB"
    elif size_bytes < 1024 ** 3:
        return f"{size_bytes / (1024 ** 2):.2f} MB"
    else:
        return f"{size_bytes / (1024 ** 3):.2f} GB"

def _format_date(timestamp: float) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")

def _display_info(item):
    """
    Helper to print detailed information about a selected item.
    """
    import os
    import stat

    kind, obj = item

    if kind == "app":
        display_name = obj["display_name"]
        path_str = obj["path"]
        is_uwp = obj.get("is_uwp", False)

        print(f"--- Information: {display_name} ---")
        print(f"Type: Application")
        
        if is_uwp:
            print(f"Location: {path_str} [UWP / Store App]")
        else:
            print(f"Executable Location: {path_str}")
            try:
                if os.path.exists(path_str):
                    st = os.stat(path_str)
                    print(f"File Size: {_format_size(st.st_size)}")
                    print(f"Created Date: {_format_date(st.st_ctime)}")
                    print(f"Modified Date: {_format_date(st.st_mtime)}")
            except Exception:
                pass
        print()
    
    else:
        # File or Folder
        sr = obj
        path = sr.path
        is_dir = sr.is_dir
        
        print(f"--- Information: {path.name} ---")
        if is_dir:
            print("Type: Folder")
        else:
            ext = path.suffix if path.suffix else "None"
            print(f"Type: File")
            print(f"Extension: {ext}")
            
        print(f"Location: {path}")
        
        try:
            st = os.stat(path)
            if not is_dir:
                print(f"Size: {_format_size(st.st_size)}")
            print(f"Created Date: {_format_date(st.st_ctime)}")
            print(f"Last Modified Date: {_format_date(st.st_mtime)}")
            
            is_readonly = "Yes" if not (st.st_mode & stat.S_IWRITE) else "No"
            print(f"Read-only: {is_readonly}")
            
            # Windows hidden attribute
            import ctypes
            try:
                attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
                is_hidden = "Yes" if attrs != -1 and (attrs & 2) else "No"
                print(f"Hidden: {is_hidden}")
            except Exception:
                pass
                
            if is_dir:
                # Calculate folder stats (shallow approximation to avoid long hangs on huge dirs)
                total_files = 0
                total_dirs = 0
                total_size = 0
                try:
                    for root, dirs, files in os.walk(path):
                        total_dirs += len(dirs)
                        total_files += len(files)
                        for f in files:
                            try:
                                fp = os.path.join(root, f)
                                total_size += os.path.getsize(fp)
                            except OSError:
                                pass
                except OSError:
                    pass
                    
                print(f"Total Files: {total_files}")
                print(f"Total Folders: {total_dirs}")
                print(f"Total Size: {_format_size(total_size)}")
                
        except Exception as e:
            print(f"Could not read detailed stats: {e}")
            
        print()


def open_command(args: dict):
    """
    Routes the open command in priority order:
      1. Applications — indexed app search
      2. Files  — unified ranked search (files only)
      3. Folders — unified ranked search (folders only)
    """
    target = args.get("target", "")
    target_type = args.get("target_type", "any")
    allowed_extensions = args.get("allowed_extensions")

    if not target:
        print("Error: No target provided.")
        print()
        return

    if allowed_extensions:
        # Search ONLY files of the specific type
        results = search_all(target, filter_type="file", allowed_extensions=allowed_extensions)
        if not results:
            print(f'No matching files of the requested type found for "{target}".')
            print()
            logger.warning(f"No file found for '{target}' with extensions {allowed_extensions}")
            return
        _handle_open_results(target, results)
        return

    if target_type == "folder":
        # Search ONLY folders
        results = search_all(target, filter_type="folder")
        if not results:
            print(f'No folder named "{target}" was found.')
            print()
            logger.warning(f"No folder found for '{target}'")
            return
        _handle_open_results(target, results)
        return

    # Priority 1: Installed applications
    app_matches = search_applications(target)
    if app_matches:
        _handle_open_app_matches(target, app_matches)
        return

    # Priority 2: Files
    file_results = search_all(target, filter_type="file")
    if file_results:
        _handle_open_results(target, file_results)
        return

    # Priority 3: Folders
    folder_results = search_all(target, filter_type="folder")
    if folder_results:
        _handle_open_results(target, folder_results)
        return

    # Nothing found at all
    print(f'Nothing matching "{target}" was found.')
    print()
    logger.warning(f"No file, folder, or application found for '{target}'")

def _handle_open_file(filename: str):
    """
    Searches for and opens a file by name (explicit extension path).
    """
    from search_engine import search_files
    results = search_files(filename)

    if not results:
        print(f'No file named "{filename}" was found.')
        print()
        return

    if len(results) == 1:
        file_path = results[0].path
        print(f"✓ Opening {filename}...")
        try:
            logger.info(f"Opening file: {file_path}")
            _launch_path(file_path)
            print()
        except Exception as e:
            error_msg = f"Failed to open '{file_path}'. Error: {e}"
            print(error_msg)
            print()
            logger.error(error_msg)
        return

    # Multiple matches found — show ranked, icon-decorated list
    store_search_state(results)
    selected = interactive_select(
        results,
        lambda item, idx: format_result_line(item, idx),
        f'I found multiple files named "{filename}":'
    )
    if not selected:
        return

    file_path = selected.path
    print(f"✓ Opening {filename}...")
    try:
        logger.info(f"Opening file: {file_path}")
        _launch_path(file_path)
        print()
    except Exception as e:
        error_msg = f"Failed to open '{file_path}'. Error: {e}"
        print(error_msg)
        print()
        logger.error(error_msg)


def _handle_open_results(query: str, results):
    """
    Opens a file or folder from a unified search result list.
    If there's exactly one match, opens it directly.
    Otherwise displays a ranked, icon-decorated picker.
    """
    if len(results) == 1:
        item = results[0]
        kind = "folder" if item.is_dir else "file"
        print(f'✓ Opening {kind} "{item.path.name}"...')
        try:
            logger.info(f"Opening {kind}: {item.path}")
            _launch_path(item.path)
            print()
        except Exception as e:
            error_msg = f"Failed to open '{item.path}'. Error: {e}"
            print(error_msg)
            print()
            logger.error(error_msg)
        return

    # Multiple matches — display ranked list with icons
    store_search_state(results)
    selected = interactive_select(
        results,
        lambda item, idx: format_result_line(item, idx)
    )
    if not selected:
        return

    kind = "folder" if selected.is_dir else "file"
    print(f'✓ Opening {kind} "{selected.path.name}"...')
    try:
        logger.info(f"Opening {kind}: {selected.path}")
        _launch_path(selected.path)
        print()
    except Exception as e:
        error_msg = f"Failed to open '{selected.path}'. Error: {e}"
        print(error_msg)
        print()
        logger.error(error_msg)


def _handle_open_app(app_name: str):
    """
    Searches for and launches an application (internal, always searches).
    """
    matches = search_applications(app_name)
    _handle_open_app_matches(app_name, matches)


def _handle_open_app_matches(app_name: str, matches: list[dict]):
    """
    Presents and launches application matches that have already been retrieved.
    """
    if len(matches) == 0:
        print(f'Application "{app_name}" was not found.')
        print()
        logger.warning(f"Application search failed for '{app_name}'")
        return

    if len(matches) == 1:
        _launch_app(matches[0])
        return

    # Multiple matches found
    selected = interactive_select(
        matches,
        lambda app, idx: f"{idx}. {app['display_name']}",
        "I found multiple matches:"
    )
    if not selected:
        return

    _launch_app(selected)

def _launch_app(app_dict: dict):
    """Launches or focuses the given application dictionary."""
    import threading
    display_name = app_dict["display_name"]
    path = app_dict["path"]
    is_uwp = app_dict.get("is_uwp", False)

    # 1. Try to focus the app if it's already running
    if focus_existing_app(display_name):
        print(f"✓ Brought {display_name} to the front.")
        print()
        return

    # 2. Launch it fresh
    print(f"✓ Opening {display_name}...")
    try:
        logger.info(f"Opening application: {display_name} ({path})")
        if is_uwp:
            # Native UWP/Store App launching via shell
            subprocess.Popen(f'explorer shell:AppsFolder\\{path}', shell=True)
        else:
            os.startfile(path)
        print()
    except Exception as e:
        error_msg = f"Failed to open '{display_name}'. Error: {e}"
        print(error_msg)
        print()
        logger.error(error_msg)
        return

    # 3. Wait for the new window to appear and maximize it (background thread
    #    so ZERO's REPL stays responsive).
    def _maximize_when_ready():
        wait_and_maximize_new_window(display_name)

    t = threading.Thread(target=_maximize_when_ready, daemon=True)
    t.start()
