from logger import logger
from app_aliases import ALIASES
from app_index import app_indexer

def start_app_indexer():
    app_indexer.start_indexing()

def refresh_applications() -> int:
    """Rebuilds the index and returns the total number of unique apps."""
    return app_indexer.rebuild_index()

def search_applications(app_name: str) -> list[dict]:
    """
    Searches for an application to launch.

    Resolution order:
      1. Alias lookup — if the query (case-insensitive) matches a known alias,
         search the index for that canonical name directly. This guarantees that
         e.g. "chrome" maps to "Google Chrome" and not chrome_proxy.
      2. Direct index search — partial / prefix matching against all indexed names.

    Returns a deduplicated list of application dicts sorted by relevance.
    """
    app_lower = app_name.lower().strip()
    logger.info(f"Searching for application: '{app_name}'")

    # 1. Alias lookup — resolve to canonical name first
    if app_lower in ALIASES:
        canonical_name = ALIASES[app_lower]
        logger.info(f"Alias match: '{app_name}' -> '{canonical_name}'")
        matches = app_indexer.search(canonical_name)
        if matches:
            return matches
        # Alias defined but not in index — fall through to direct search
        logger.warning(f"Alias '{canonical_name}' not found in index, falling back to direct search.")

    # 2. Direct index search (partial matching)
    matches = app_indexer.search(app_name)
    return matches
