import sys
import os
sys.stdout.reconfigure(encoding='utf-8')
from pathlib import Path
from search_engine import search_all, format_result_line, _classify, _is_noisy_filename, SearchResult

# Create a bunch of dummy files in a temp directory inside Desktop to test
import os
import shutil

test_dir = Path.home() / "Desktop" / "test_smart_search"
if test_dir.exists():
    shutil.rmtree(test_dir)
test_dir.mkdir(parents=True)

# ------------------------------------------------------------------ #
# Tier test files                                                      #
# ------------------------------------------------------------------ #
# 1. Exact name match: "test_query"
(test_dir / "test_query").mkdir()
# 2. Exact filename match: "test_query.txt"
(test_dir / "test_query.txt").touch()
# 3. Starts with the query: "test_query_suffix.txt"
(test_dir / "test_query_suffix.txt").touch()
# 4. Whole-word match: "a test_query thing.txt"
(test_dir / "a test_query thing.txt").touch()
# 5. Contains the query: "atest_queryb.txt"
(test_dir / "atest_queryb.txt").touch()
# 6. Path match: query appears in path only
path_match_dir = test_dir / "test_query_folder"
path_match_dir.mkdir()
(path_match_dir / "unrelated.txt").touch()
# 7. Weak substring match (subsequence): letters scattered
(test_dir / "txexsxtx_xqxuxexrxy.txt").touch()

# ------------------------------------------------------------------ #
# Noise-penalty test files                                             #
# ------------------------------------------------------------------ #
# Noisy: timestamp in a long filename
(test_dir / "Screenshot 2026-06-19 test_query 193828.png").touch()
# Noisy: GUID-based
(test_dir / "test_query-{a1b2c3d4-e5f6-7890-abcd-ef1234567890}.tmp").touch()
# Noisy: cache prefix
(test_dir / "cache_test_query_abc.dat").touch()

# ------------------------------------------------------------------ #
# Run search                                                           #
# ------------------------------------------------------------------ #
results = search_all("test_query", filter_type="any")
# Filter to only the test_dir for clarity
results = [r for r in results if "test_smart_search" in str(r.path)]

print("=" * 60)
print("Search Results for 'test_query' (ranked):")
print("=" * 60)
for idx, r in enumerate(results, 1):
    noisy = "  [NOISY]" if r.relevance >= SearchResult.NOISE_PENALTY else ""
    print(f"{format_result_line(r, idx, Path.home())}  -> relevance: {r.relevance}{noisy}")
print()

# ------------------------------------------------------------------ #
# Assertions: check relative ordering                                  #
# ------------------------------------------------------------------ #
errors = []

def find_result(name_part):
    for r in results:
        if name_part in r.path.name:
            return r
    return None

exact_dir = find_result("test_query")
# The folder named exactly "test_query" — match by checking is_dir and exact name
exact_dir = next((r for r in results if r.path.name == "test_query" and r.is_dir), None)
exact_file = next((r for r in results if r.path.name == "test_query.txt"), None)
starts_with = next((r for r in results if r.path.name == "test_query_suffix.txt"), None)
whole_word = next((r for r in results if r.path.name == "a test_query thing.txt"), None)
contains = next((r for r in results if r.path.name == "atest_queryb.txt"), None)
path_match = next((r for r in results if r.path.name == "unrelated.txt"), None)
weak = next((r for r in results if r.path.name == "txexsxtx_xqxuxexrxy.txt"), None)
noisy_ts = next((r for r in results if "Screenshot" in r.path.name), None)
noisy_guid = next((r for r in results if "{a1b2c3d4" in r.path.name), None)
noisy_cache = next((r for r in results if r.path.name.startswith("cache_")), None)

# Tier ordering
if exact_dir and exact_file:
    if exact_dir.relevance > exact_file.relevance:
        errors.append(f"Exact dir ({exact_dir.relevance}) should rank <= exact file ({exact_file.relevance})")

if exact_file and starts_with:
    if exact_file.relevance >= starts_with.relevance:
        errors.append(f"Exact file ({exact_file.relevance}) should rank < starts_with ({starts_with.relevance})")

if starts_with and whole_word:
    if starts_with.relevance >= whole_word.relevance:
        errors.append(f"Starts-with ({starts_with.relevance}) should rank < whole_word ({whole_word.relevance})")

if whole_word and contains:
    if whole_word.relevance >= contains.relevance:
        errors.append(f"Whole-word ({whole_word.relevance}) should rank < contains ({contains.relevance})")

if contains and path_match:
    if contains.relevance >= path_match.relevance:
        errors.append(f"Contains ({contains.relevance}) should rank < path_match ({path_match.relevance})")

if path_match and weak:
    if path_match.relevance >= weak.relevance:
        errors.append(f"Path-match ({path_match.relevance}) should rank < weak ({weak.relevance})")

# Noise penalty checks
for label, noisy_r in [("timestamp", noisy_ts), ("GUID", noisy_guid), ("cache", noisy_cache)]:
    if noisy_r and weak:
        if noisy_r.relevance <= weak.relevance:
            errors.append(f"Noisy {label} ({noisy_r.relevance}) should rank > clean weak ({weak.relevance})")

# ------------------------------------------------------------------ #
# _is_noisy_filename unit checks                                       #
# ------------------------------------------------------------------ #
print("_is_noisy_filename unit tests:")
noisy_cases = [
    ("Screenshot 2026-06-19 193828.png", True),
    ("Launch-backup-2026.06.29.log", True),
    ("cache_data_001.dat", True),
    ("tmp_session.log", True),
    ("{a1b2c3d4-e5f6-7890-abcd-ef1234567890}.tmp", True),
    ("a1b2c3d4e5f6a1b2c3d4e5f6.bin", True),
    ("report.pdf", False),
    ("notes.txt", False),
    ("99", False),
    ("99.txt", False),
    ("my_project", False),
]
for name, expected in noisy_cases:
    actual = _is_noisy_filename(name)
    status = "✓" if actual == expected else "✗"
    if actual != expected:
        errors.append(f"_is_noisy_filename('{name}'): expected {expected}, got {actual}")
    print(f"  {status} '{name}' -> {actual} (expected {expected})")

print()

# ------------------------------------------------------------------ #
# Report                                                               #
# ------------------------------------------------------------------ #
if errors:
    print("FAILURES:")
    for e in errors:
        print(f"  ✗ {e}")
    print()
else:
    print("✓ All ranking assertions passed.")
    print()

# cleanup
shutil.rmtree(test_dir)
