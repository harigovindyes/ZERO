"""
search_engine.py — Shared search engine for ZERO

Provides a single, ranked search that is used by open, rename, copy, and
future move/delete commands.

Features:
  • Skips development/build directories (node_modules, .git, etc.)
  • Ranks results by relevance (exact → starts-with → partial)
  • Caps displayed results at MAX_DISPLAY (15)
  • Displays 📁/📄 icons for folders/files
"""

import logging
import os
import re
from pathlib import Path
from logger import logger

# ------------------------------------------------------------------ #
# Configuration                                                        #
# ------------------------------------------------------------------ #

MAX_DISPLAY = 15

# Directories to skip entirely during recursive search.
# All comparisons are case-insensitive.
IGNORED_DIRS: set[str] = {
    "node_modules",
    ".git",
    "__pycache__",
    "venv",
    ".venv",
    "dist",
    "build",
    "target",
    "bin",
    "obj",
    ".cache",
}

# Standard user directories to search (OneDrive-aware).
_USER_FOLDER_NAMES = [
    "Desktop", "Documents", "Downloads", "Pictures", "Videos", "Music"
]


# ------------------------------------------------------------------ #
# State Management (for 'show more')                                   #
# ------------------------------------------------------------------ #

_stored_results: list['SearchResult'] = []
_stored_offset: int = 0

def clear_search_state():
    global _stored_results, _stored_offset
    _stored_results = []
    _stored_offset = 0

def store_search_state(results: list['SearchResult']):
    global _stored_results, _stored_offset
    _stored_results = results
    _stored_offset = MAX_DISPLAY

def show_more_results():
    global _stored_offset

    if not _stored_results:
        print("There are no additional search results.")
        print()
        return

    if _stored_offset >= len(_stored_results):
        print("End of results.")
        print()
        return

    user_home = Path.home()
    total = len(_stored_results)

    start = _stored_offset
    end = start + MAX_DISPLAY
    shown = _stored_results[start:end]

    for idx, result in enumerate(shown, start + 1):
        print(format_result_line(result, idx, user_home))

    _stored_offset = end

    if _stored_offset < total:
        print('\n  Type "show more" to continue.')
    else:
        print('\n  End of results.')

    print()


# ------------------------------------------------------------------ #
# Helpers                                                              #
# ------------------------------------------------------------------ #

def _get_search_dirs() -> list[Path]:
    """
    Returns the list of top-level user directories to search.
    Handles OneDrive redirection: prefers the OneDrive path when present,
    then falls back to the local profile path.
    """
    user_home = Path.home()
    onedrive = user_home / "OneDrive"

    search_dirs: list[Path] = []
    for d in _USER_FOLDER_NAMES:
        od_path = onedrive / d
        if od_path.exists():
            search_dirs.append(od_path)

        local_path = user_home / d
        if local_path.exists() and local_path not in search_dirs:
            search_dirs.append(local_path)

    return search_dirs


# ------------------------------------------------------------------ #
# Result container                                                     #
# ------------------------------------------------------------------ #

class SearchResult:
    """A single search result (file or folder)."""

    __slots__ = ("path", "is_dir", "depth", "relevance", "is_system")

    # Relevance tiers (lower = better rank)
    EXACT_NAME = 10
    EXACT_STEM = 20
    STARTS_WITH = 30
    WHOLE_WORD = 40
    CONTAINS = 50
    PATH_MATCH = 55
    WEAK_SUBSTRING = 60

    # Penalty added to relevance for noisy/generated filenames
    NOISE_PENALTY = 100

    def __init__(self, path: Path, *, is_dir: bool, depth: int, relevance: int, is_system: bool = False):
        self.path = path
        self.is_dir = is_dir
        self.depth = depth
        self.relevance = relevance
        self.is_system = is_system

    @property
    def sort_key(self):
        """Sort: system folders first, then relevance, then depth, then name."""
        return (0 if self.is_system else 1, self.relevance, self.depth, self.path.name.lower())


# ------------------------------------------------------------------ #
# Noise detection                                                      #
# ------------------------------------------------------------------ #

# Pre-compiled patterns for noisy/generated filenames.
_TIMESTAMP_RE = re.compile(
    r'\d{4}[-._]\d{2}[-._]\d{2}'
    r'|\d{8,}'
    r'|\d{2}[-._]\d{2}[-._]\d{4}'
)
_GUID_RE = re.compile(
    r'[{(]?[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}[)}]?',
    re.IGNORECASE,
)
_LONG_HEX_RE = re.compile(r'[0-9a-f]{16,}', re.IGNORECASE)
_URL_ENCODED_RE = re.compile(r'(%[0-9A-Fa-f]{2}.*){3,}')
_CACHE_PREFIX_RE = re.compile(
    r'^(cache[_-]|tmp[_-]|temp[_-]|\.cache|\.tmp)', re.IGNORECASE
)


def _is_noisy_filename(name: str) -> bool:
    """
    Returns True when *name* looks like a generated, cached, or
    machine-produced filename that should receive a ranking penalty.

    Detects timestamps, GUIDs, long hex hashes, URL-encoded strings,
    and cache/temp prefixes.
    """
    if _CACHE_PREFIX_RE.search(name):
        return True
    if _GUID_RE.search(name):
        return True
    if _LONG_HEX_RE.search(name):
        return True
    if _URL_ENCODED_RE.search(name):
        return True
    # Timestamp check: must also have non-digit context so we don't
    # penalise filenames that *are* the query (e.g. "99").
    if _TIMESTAMP_RE.search(name) and len(name) > 20:
        return True
    return False


# ------------------------------------------------------------------ #
# Core search functions                                                #
# ------------------------------------------------------------------ #

def _classify(name_lower: str, stem_lower: str, query_lower: str,
              path_lower: str = "") -> int | None:
    """
    Determine the relevance tier for a candidate name based on scoring priority.
    Returns the score (lower is better) or None if no match.

    Ranking priority:
    1. Exact name match
    2. Exact filename match (stem)
    3. Starts with the query
    4. Whole-word match
    5. Contains the query (filename)
    6. Path match (query appears in the path but not the filename)
    7. Weak substring match

    A noise penalty is added when the filename looks generated
    (timestamps, GUIDs, hashes, cache files).
    """
    score: int | None = None

    # 1. Exact name match
    if name_lower == query_lower:
        score = SearchResult.EXACT_NAME

    # 2. Exact filename match (stem)
    elif stem_lower == query_lower:
        score = SearchResult.EXACT_STEM

    # 3. Starts with the query
    elif name_lower.startswith(query_lower) or stem_lower.startswith(query_lower):
        score = SearchResult.STARTS_WITH

    # 4. Whole-word match
    elif re.search(rf'\b{re.escape(query_lower)}\b', name_lower):
        score = SearchResult.WHOLE_WORD

    # 5. Contains the query (filename)
    elif query_lower in name_lower or query_lower in stem_lower:
        score = SearchResult.CONTAINS

    # 5b. Contains normalized query (e.g. "physics notes" vs "physics_notes_2025.txt")
    elif (query_lower.replace(" ", "_") in name_lower or 
          query_lower.replace(" ", "-") in name_lower or 
          query_lower.replace(" ", "") in name_lower):
        score = SearchResult.CONTAINS

    # 5c. All query words present in filename
    elif len(query_lower.split()) > 1 and all(w in name_lower for w in query_lower.split()):
        score = SearchResult.CONTAINS

    # 6. Path match — query appears in a parent directory, not the filename
    elif path_lower and query_lower in path_lower:
        score = SearchResult.PATH_MATCH

    else:
        # 7. Weak substring match (subsequence)
        idx = 0
        for char in query_lower:
            idx = name_lower.find(char, idx)
            if idx == -1:
                break
            idx += 1
        else:
            score = SearchResult.WEAK_SUBSTRING

    # Apply noise penalty for generated/low-signal filenames
    if score is not None and _is_noisy_filename(name_lower):
        score += SearchResult.NOISE_PENALTY

    return score


def search_all(query: str, filter_type: str = "any", allowed_extensions: list[str] | None = None) -> list[SearchResult]:
    """
    Recursively searches standard user directories for files and/or folders
    matching *query* (case-insensitive).

    Results are ranked by relevance → depth → alphabetical name.

    Args:
        query:   The search term.
        filter_type: "file", "folder", or "any".
        allowed_extensions: Optional list of extensions to restrict file search (e.g. ['.png', '.jpg']).

    Returns:
        A list of SearchResult objects, sorted best-match-first.
    """
    query_lower = query.lower().strip()
    if not query_lower:
        return []
        
    clear_search_state()
    
    include_files = filter_type in ("file", "any")
    include_folders = filter_type in ("folder", "any")

    results: list[SearchResult] = []
    seen: set[Path] = set()
    search_dirs = _get_search_dirs()

    logger.info(f"Search engine: searching for '{query}' (filter={filter_type})")

    # Per-directory logging is DEBUG-only and gated: on a full profile walk this
    # used to write tens of thousands of lines per search (49 MB log file).
    debug_enabled = logger.isEnabledFor(logging.DEBUG)

    for base_dir in search_dirs:
        base_depth = len(base_dir.parts)

        for root, dirs, filenames in os.walk(base_dir):
            # --- Prune ignored directories in-place (stops os.walk descending) ---
            dirs[:] = [
                d for d in dirs
                if d.lower() not in IGNORED_DIRS
            ]

            current_root = Path(root)
            current_depth = len(current_root.parts) - base_depth

            if debug_enabled:
                logger.debug(f"Searching directory: {current_root}")

            # -- Folder matches --
            if include_folders:
                for dir_name in dirs:
                    dir_lower = dir_name.lower()
                    path_lower = str(current_root / dir_name).lower()
                    relevance = _classify(dir_lower, dir_lower, query_lower, path_lower)
                    if relevance is not None:
                        match_path = current_root / dir_name
                        if match_path not in seen:
                            seen.add(match_path)
                            results.append(SearchResult(
                                match_path,
                                is_dir=True,
                                depth=current_depth,
                                relevance=relevance,
                            ))
                            if debug_enabled:
                                logger.debug(f"Found matching folder: {match_path}")

            # -- File matches --
            if include_files:
                for file_name in filenames:
                    if allowed_extensions:
                        ext = Path(file_name).suffix.lower()
                        if ext not in allowed_extensions:
                            continue

                    file_lower = file_name.lower()
                    stem_lower = Path(file_name).stem.lower()
                    path_lower = str(current_root / file_name).lower()
                    relevance = _classify(file_lower, stem_lower, query_lower, path_lower)
                    if relevance is not None:
                        match_path = current_root / file_name
                        if match_path not in seen:
                            seen.add(match_path)
                            results.append(SearchResult(
                                match_path,
                                is_dir=False,
                                depth=current_depth,
                                relevance=relevance,
                            ))
                            if debug_enabled:
                                logger.debug(f"Found matching file: {match_path}")

    # Sort by relevance (best first)
    results.sort(key=lambda r: r.sort_key)

    logger.info(f"Search complete. Found {len(results)} match(es) for '{query}'.")
    return results


def search_files(query: str) -> list[SearchResult]:
    """Convenience: search only files."""
    return search_all(query, filter_type="file")


def search_folders(query: str) -> list[SearchResult]:
    """Convenience: search only folders."""
    return search_all(query, filter_type="folder")


def resolve_destination(dest_name: str) -> list[SearchResult]:
    """
    Resolves a destination folder name by returning:
    1. Matching system folders (Desktop, Documents, etc.)
    2. Matching indexed folders (via search_all)
    """
    dest_lower = dest_name.lower().strip()
    if not dest_lower:
        return []
        
    results: list[SearchResult] = []
    
    # 1. System folders
    search_dirs = _get_search_dirs()
    for base_dir in search_dirs:
        dir_lower = base_dir.name.lower()
        relevance = _classify(dir_lower, dir_lower, dest_lower)
        if relevance is not None:
            results.append(SearchResult(
                base_dir, 
                is_dir=True, 
                depth=0, 
                relevance=relevance,
                is_system=True
            ))
            
    # 2. Indexed folders
    indexed_results = search_all(dest_name, filter_type="folder")
    
    # Combine and avoid duplicates
    seen_paths = {r.path for r in results}
    for ir in indexed_results:
        if ir.path not in seen_paths:
            seen_paths.add(ir.path)
            results.append(ir)
            
    # Re-sort since we combined two lists
    results.sort(key=lambda r: r.sort_key)
    return results


# ------------------------------------------------------------------ #
# Display helpers                                                      #
# ------------------------------------------------------------------ #

def format_result_line(result: SearchResult, index: int, user_home: Path | None = None) -> str:
    """
    Formats a single search result for terminal display.
    Example:  1. 📁 Desktop\\Games
              2. 📄 Desktop\\notes.txt
    """
    if user_home is None:
        user_home = Path.home()

    if getattr(result, "is_system", False):
        icon = "⭐"
        display_path = f"{result.path.name} [System]"
    else:
        icon = "📁" if result.is_dir else "📄"
        try:
            display_path = result.path.relative_to(user_home)
        except ValueError:
            display_path = result.path

    return f"  {index}. {icon} {display_path}"


def display_results(results: list[SearchResult], prompt_label: str = "I found multiple matches:") -> None:
    """
    Prints a numbered, icon-decorated list of results, capped at MAX_DISPLAY.
    Stores the full results so 'show more' can page through them.
    """
    store_search_state(results)
    
    user_home = Path.home()
    total = len(results)
    shown = results[:MAX_DISPLAY]

    print(prompt_label)
    print()

    for idx, result in enumerate(shown, 1):
        print(format_result_line(result, idx, user_home))

    if total > MAX_DISPLAY:
        print('\n  Type "show more" to see additional results.')

    print()


def results_to_paths(results: list[SearchResult]) -> list[Path]:
    """Extract plain Path objects from a list of SearchResults."""
    return [r.path for r in results]
