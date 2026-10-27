"""
folder_search.py — Folder search (delegates to the shared search engine).

Maintains the same public API so that all existing callers continue to work.
"""

from pathlib import Path
from search_engine import search_folders, results_to_paths


def search_user_folders(query: str) -> list[Path]:
    """
    Recursively searches standard user directories for folders whose name
    matches *query* (case-insensitive).

    Returns a list of matching absolute Path objects, ranked by relevance
    (exact match → starts-with → partial, then by depth).
    """
    results = search_folders(query)
    return results_to_paths(results)
