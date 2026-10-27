"""
file_search.py — File search (delegates to the shared search engine).

Maintains the same public API so that all existing callers continue to work.
"""

from pathlib import Path
from search_engine import search_files, results_to_paths


def search_user_directories(filename: str) -> list[Path]:
    """
    Recursively searches standard user directories for the given filename.
    Returns a list of matching absolute Path objects, ranked by relevance.
    """
    results = search_files(filename)
    return results_to_paths(results)
