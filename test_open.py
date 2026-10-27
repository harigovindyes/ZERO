import os
from pathlib import Path
import subprocess

p = Path.home() / "Desktop" / "test_image.png"
p.touch()

print("Trying os.startfile...")
try:
    os.startfile(p)
    print("os.startfile didn't throw, but did it open?")
except Exception as e:
    print(e)

print("Trying explorer...")
try:
    subprocess.Popen(f'explorer "{p}"', shell=True)
    print("explorer launched")
except Exception as e:
    print(e)
