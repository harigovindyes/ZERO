import os
from pathlib import Path
import subprocess

p = Path.home() / "Desktop" / "test_image.png"
if not p.exists():
    p.touch()

print("Using start command...")
try:
    # Use cmd.exe's built-in start command
    subprocess.Popen(f'cmd /c start "" "{p}"', shell=True)
    print("start command executed")
except Exception as e:
    print("Error:", e)
