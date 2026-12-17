"""Windows named-mutex helpers for ZERO GUI single-instance startup."""

from __future__ import annotations

import ctypes
import sys
from typing import Optional


ERROR_ALREADY_EXISTS = 183


class SingleInstanceGuard:
    """Hold a per-user Windows named mutex for the lifetime of the GUI."""

    def __init__(self, name: str = "Local\\ZERO-GUI-SingleInstance"):
        self.name = name
        self.handle: Optional[int] = None
        self.acquired = False

    def acquire(self) -> bool:
        if not sys.platform.startswith("win"):
            return True
        try:
            kernel32 = ctypes.windll.kernel32
            try:
                kernel32.CreateMutexW.argtypes = [
                    ctypes.c_void_p,
                    ctypes.c_bool,
                    ctypes.c_wchar_p,
                ]
                kernel32.CreateMutexW.restype = ctypes.c_void_p
            except (AttributeError, TypeError):
                pass
            handle = kernel32.CreateMutexW(None, True, self.name)
            if not handle:
                return True
            self.handle = int(handle)
            error = kernel32.GetLastError()
            self.acquired = error != ERROR_ALREADY_EXISTS
            return self.acquired
        except Exception:
            # Fail open: starting the GUI is preferable to a brittle mutex.
            return True

    def release(self) -> None:
        if not self.acquired or not self.handle:
            return
        try:
            ctypes.windll.kernel32.CloseHandle(self.handle)
        except Exception:
            pass
        self.handle = None
        self.acquired = False
