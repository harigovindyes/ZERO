import os
from pathlib import Path
import time

p = Path.home() / "Desktop" / "test_uwp.png"
if not p.exists():
    with open(p, "wb") as f:
        # A tiny valid PNG to avoid invalid file errors from viewer
        f.write(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82')

print("Opening with os.startfile(Path)")
try:
    os.startfile(p)
    print("Success 1")
except Exception as e:
    print("Fail 1", e)

time.sleep(1)

print("Opening with os.startfile(str(Path))")
try:
    os.startfile(str(p))
    print("Success 2")
except Exception as e:
    print("Fail 2", e)

time.sleep(1)

print("Opening with os.startfile(str(Path.absolute()))")
try:
    os.startfile(str(p.absolute()))
    print("Success 3")
except Exception as e:
    print("Fail 3", e)

