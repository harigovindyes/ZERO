import sys
from pathlib import Path
from selection_manager import interactive_select
from search_engine import SearchResult

def dummy_formatter(item, idx):
    return f"{idx}. {item.path.name} (rel: {item.relevance})"

# Case 1: single item
res1 = [SearchResult(Path("a"), is_dir=False, depth=0, relevance=10)]
print("Case 1:", interactive_select(res1, dummy_formatter).path.name)

# Case 2: two items, first is clearly better (10 vs 30)
res2 = [
    SearchResult(Path("a"), is_dir=False, depth=0, relevance=10),
    SearchResult(Path("ab"), is_dir=False, depth=0, relevance=30)
]
print("Case 2:", interactive_select(res2, dummy_formatter).path.name)

# Case 3: two items, same relevance (10 vs 10). Should return None since we don't have interactive input in this test script?
# Wait, input() will hang! I'll mock input.
import builtins
builtins.input = lambda prompt: "1"

res3 = [
    SearchResult(Path("a"), is_dir=False, depth=0, relevance=10),
    SearchResult(Path("b"), is_dir=False, depth=0, relevance=10)
]
print("Case 3:", interactive_select(res3, dummy_formatter).path.name)

