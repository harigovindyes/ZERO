import sys
from parser import parse_command
from search_engine import search_all
from pathlib import Path
import os

print("Testing parser...")
cases = [
    "open photo sunset",
    "open video trailer",
    "open code main.py",
    "open document",
    "open some random query"
]
for case in cases:
    parsed = parse_command(case)
    print(f"'{case}' -> {parsed}")

print("\nTesting search filter...")
# Create a test directory with a few files
test_dir = Path.home() / "Desktop" / "test_filetypes"
test_dir.mkdir(exist_ok=True)
(test_dir / "sunset.png").touch()
(test_dir / "sunset.jpg").touch()
(test_dir / "sunset.txt").touch()

res = search_all("sunset", filter_type="file", allowed_extensions=[".png", ".jpg"])
print(f"Found {len(res)} matching allowed extensions for 'sunset':")
for r in res:
    if "test_filetypes" in str(r.path):
        print(" -", r.path.name)
