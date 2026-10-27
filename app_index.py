import os
import re
import threading
import subprocess
import json
import string
from pathlib import Path
from logger import logger

# Patterns that identify helper/auxiliary executables — never the main application.
_HELPER_PATTERNS = re.compile(
    r'(_proxy|_launcher|_pwa_launcher|crashhandler|crashreporter|crash_handler|'
    r'crash_reporter|updater|update_helper|autoupdate|uninstall|uninstaller|'
    r'uninst|setup|installer|_helper|helper_app|servicehost|notificationhelper|'
    r'elevationhelper|nclauncher)',
    re.IGNORECASE
)


def _is_helper_app(name: str) -> bool:
    """Returns True if the given executable/app name looks like a helper or auxiliary process."""
    return bool(_HELPER_PATTERNS.search(name))


def normalize_name(name: str) -> str:
    """Removes spaces and punctuation, and converts to lowercase."""
    if not name:
        return ""
    translator = str.maketrans('', '', string.punctuation)
    s = name.translate(translator)
    return s.replace(" ", "").lower()


class AppIndexer:
    def __init__(self):
        # Maps normalized name to list of dicts: {"display_name": str, "path": str, "is_uwp": bool}
        self.index = {}
        self.is_built = False
        self._lock = threading.Lock()
        self._build_thread = None

    def start_indexing(self):
        self._build_thread = threading.Thread(target=self._build_index, daemon=True)
        self._build_thread.start()

    def rebuild_index(self):
        """Forces a rebuild of the index."""
        logger.info("Rebuilding application index requested.")
        self.is_built = False
        self.start_indexing()
        self.wait_for_index()
        return len(self.index)

    def wait_for_index(self):
        if self._build_thread and self._build_thread.is_alive():
            self._build_thread.join()

    def _add_to_index(self, display_name: str, path: str, is_uwp: bool = False):
        # Filter out helper apps by their display name and the executable filename
        if _is_helper_app(display_name):
            return
        if not is_uwp and _is_helper_app(Path(path).stem):
            return

        norm = normalize_name(display_name)
        if not norm:
            return

        if norm not in self.index:
            self.index[norm] = []

        # Prevent exact duplicate paths
        for item in self.index[norm]:
            if item["path"] == path:
                return

        self.index[norm].append({
            "display_name": display_name,
            "path": path,
            "is_uwp": is_uwp
        })

    def _build_index(self):
        with self._lock:
            if self.is_built:
                return
            logger.info("Starting application index build...")
            self.index.clear()

            # 1. PowerShell Get-StartApps (Covers all UWP apps and Start Menu shortcuts!)
            try:
                cmd = 'powershell -NoProfile -Command "Get-StartApps | ConvertTo-Json"'
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

                result = subprocess.run(cmd, capture_output=True, text=True, startupinfo=startupinfo)
                if result.returncode == 0 and result.stdout.strip():
                    apps = json.loads(result.stdout)
                    if isinstance(apps, dict):
                        apps = [apps]
                    for app in apps:
                        name = app.get("Name", "")
                        appid = app.get("AppID", "")
                        if name and appid:
                            self._add_to_index(name, appid, is_uwp=True)
            except Exception as e:
                logger.error(f"Failed to get StartApps: {e}")

            # 2. Program Files & Program Files (x86) for standalone EXEs
            prog_files = os.environ.get("PROGRAMFILES", "C:\\Program Files")
            prog_files_x86 = os.environ.get("PROGRAMFILES(X86)", "C:\\Program Files (x86)")
            self._scan_directory(Path(prog_files), [".exe"])
            self._scan_directory(Path(prog_files_x86), [".exe"])

            # 3. Desktop Shortcuts
            user_desktop = Path.home() / "Desktop"
            public_desktop = Path(os.environ.get("PUBLIC", "C:\\Users\\Public")) / "Desktop"
            self._scan_directory(user_desktop, [".lnk"])
            self._scan_directory(public_desktop, [".lnk"])

            # 4. Built-ins fallback (for core system binaries)
            builtins = {
                "Calculator": "calc.exe",
                "Command Prompt": "cmd.exe",
                "Microsoft Paint": "mspaint.exe",
                "File Explorer": "explorer.exe",
                "Notepad": "notepad.exe",
                "Task Manager": "taskmgr.exe",
                "Snipping Tool": "snippingtool.exe",
                "Settings": "ms-settings:"
            }
            for name, exe in builtins.items():
                self._add_to_index(name, exe, is_uwp=False)

            self.is_built = True
            logger.info(f"Application index built successfully. Found {len(self.index)} unique application names.")

    def _scan_directory(self, base_path: Path, extensions: list[str]):
        if not base_path.exists():
            return

        for root, _, files in os.walk(base_path):
            for file in files:
                ext = Path(file).suffix.lower()
                if ext in extensions:
                    stem = Path(file).stem
                    # Skip helper executables at scan time
                    if _is_helper_app(stem):
                        continue
                    full_path = str(Path(root) / file)
                    self._add_to_index(stem, full_path, is_uwp=False)

    def search(self, query: str) -> list[dict]:
        self.wait_for_index()
        norm_query = normalize_name(query)
        if not norm_query:
            return []

        exact_matches = []
        starts_with = []
        contains = []

        with self._lock:
            for norm_name, items in self.index.items():
                if norm_name == norm_query:
                    exact_matches.extend(items)
                elif norm_name.startswith(norm_query):
                    starts_with.extend(items)
                elif norm_query in norm_name:
                    contains.extend(items)

        # If there is an exact key match, return only those (deduplicated by display_name).
        # This ensures typing e.g. "Google Chrome" returns only the single Chrome entry.
        if exact_matches:
            return _dedup_by_display_name(exact_matches)

        # Combine prefix + partial results, deduplicate
        combined = _dedup_by_display_name(starts_with + contains)
        return combined


def _dedup_by_display_name(items: list[dict]) -> list[dict]:
    """
    Deduplicates a list of app dicts by their normalized display_name.
    When duplicates exist, the first occurrence (highest priority) is kept.
    """
    seen_names = set()
    seen_paths = set()
    result = []
    for item in items:
        norm = normalize_name(item["display_name"])
        path = item["path"]
        # Skip if we've already included this display_name or this exact path
        if norm in seen_names or path in seen_paths:
            continue
        seen_names.add(norm)
        seen_paths.add(path)
        result.append(item)
    return result


# Global singleton instance
app_indexer = AppIndexer()
