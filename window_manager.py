"""
window_manager.py - Window detection, focus, and maximize helpers for ZERO.

All Win32 calls are made through ctypes so no extra dependencies are required.
"""

import ctypes
import ctypes.wintypes
import os
import sys
import string
import time
from logger import logger
from version import VERSION

# ---------------------------------------------------------------------------
# Win32 constants
# ---------------------------------------------------------------------------
SW_RESTORE   = 9
SW_MAXIMIZE  = 3

# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _u32():
    return ctypes.windll.user32

def _get_window_title(hwnd) -> str:
    """Returns the text of a window handle, or an empty string on failure."""
    length = _u32().GetWindowTextLengthW(hwnd)
    if length == 0:
        return ""
    buf = ctypes.create_unicode_buffer(length + 1)
    _u32().GetWindowTextW(hwnd, buf, length + 1)
    return buf.value

def normalize_name(name: str) -> str:
    """Strips punctuation/spaces and lowercases — used for fuzzy title matching."""
    if not name:
        return ""
    translator = str.maketrans('', '', string.punctuation)
    return name.translate(translator).replace(" ", "").lower()

def _maximize_hwnd(hwnd) -> None:
    """
    Brings a window handle to the foreground and maximizes it.
    Restores first to un-minimize if needed, then maximizes.
    Uses AttachThreadInput to reliably steal focus from any foreground thread.
    """
    u32 = _u32()
    fg_thread   = u32.GetWindowThreadProcessId(u32.GetForegroundWindow(), None)
    this_thread = ctypes.windll.kernel32.GetCurrentThreadId()
    attached = False
    if fg_thread and fg_thread != this_thread:
        u32.AttachThreadInput(this_thread, fg_thread, True)
        attached = True
    try:
        u32.ShowWindow(hwnd, SW_RESTORE)    # un-minimize if needed
        u32.SetForegroundWindow(hwnd)
        u32.ShowWindow(hwnd, SW_MAXIMIZE)   # maximize
        u32.BringWindowToTop(hwnd)
    finally:
        if attached:
            u32.AttachThreadInput(this_thread, fg_thread, False)

# ---------------------------------------------------------------------------
# Single-instance enforcement (ZERO itself)
# ---------------------------------------------------------------------------

TH32CS_SNAPPROCESS = 0x00000002
_MAX_ANCESTOR_DEPTH = 16


class _PROCESSENTRY32(ctypes.Structure):
    _fields_ = [
        ("dwSize", ctypes.wintypes.DWORD),
        ("cntUsage", ctypes.wintypes.DWORD),
        ("th32ProcessID", ctypes.wintypes.DWORD),
        ("th32DefaultHeapID", ctypes.POINTER(ctypes.c_ulong)),
        ("th32ModuleID", ctypes.wintypes.DWORD),
        ("cntThreads", ctypes.wintypes.DWORD),
        ("th32ParentProcessID", ctypes.wintypes.DWORD),
        ("pcPriClassBase", ctypes.c_long),
        ("dwFlags", ctypes.wintypes.DWORD),
        ("szExeFile", ctypes.c_char * 260),
    ]


def get_zero_window():
    """Finds the ZERO terminal window by its exact title."""
    return _u32().FindWindowW(None, f"ZERO v{VERSION}")


def _window_pid(hwnd) -> int:
    """Returns the process id that owns *hwnd* (0 when unavailable)."""
    try:
        pid = ctypes.wintypes.DWORD(0)
        _u32().GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return int(pid.value)
    except Exception:
        return 0


def _ancestor_pids(pid: int) -> set:
    """
    Returns the set of process ids in this process' ancestry (itself, its
    parent, grandparent, ...).

    ZERO runs inside a terminal, so the window it displays text in belongs to
    the terminal process (Windows Terminal, conhost, VS Code, ...) — an
    *ancestor* of the Python process, never a second ZERO instance.
    """
    ancestors = {pid}
    try:
        kernel = ctypes.windll.kernel32
        snapshot = kernel.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
        if snapshot == -1:
            return ancestors

        parents = {}
        try:
            entry = _PROCESSENTRY32()
            entry.dwSize = ctypes.sizeof(_PROCESSENTRY32)
            if kernel.Process32First(snapshot, ctypes.byref(entry)):
                while True:
                    parents[int(entry.th32ProcessID)] = int(entry.th32ParentProcessID)
                    if not kernel.Process32Next(snapshot, ctypes.byref(entry)):
                        break
        finally:
            kernel.CloseHandle(snapshot)

        current = pid
        for _ in range(_MAX_ANCESTOR_DEPTH):
            parent = parents.get(current, 0)
            if not parent or parent in ancestors:
                break
            ancestors.add(parent)
            current = parent
    except Exception as e:                                   # pragma: no cover - defensive
        logger.debug(f"Could not resolve ancestor processes: {e}")
    return ancestors


def _is_own_window(hwnd) -> bool:
    """
    True when *hwnd* belongs to this process or to one of its ancestors
    (its own terminal/console window).

    ZERO sets the console title to ``ZERO v<version>``. Without this check a
    fresh launch in the same terminal finds its own window, believes another
    ZERO instance is running, and exits silently without printing anything.
    """
    if not hwnd:
        return False
    try:
        console = ctypes.windll.kernel32.GetConsoleWindow()
        if console and console == hwnd:
            return True
    except Exception:
        pass
    owner = _window_pid(hwnd)
    if owner and owner in _ancestor_pids(os.getpid()):
        return True
    return False


def focus_zero_window():
    """Brings the ZERO window to the foreground and restores if minimized."""
    hwnd = get_zero_window()
    if hwnd:
        _u32().ShowWindow(hwnd, SW_RESTORE)
        _u32().SetForegroundWindow(hwnd)


def force_focus_zero_window() -> bool:
    """
    Forcefully brings ZERO to the foreground, bypassing Windows' foreground-
    lock restriction that normally causes only the taskbar icon to flash.

    Strategy
    --------
    1. Temporarily set SPI_SETFOREGROUNDLOCKTIMEOUT to 0 so Windows permits
       the foreground switch.
    2. Use AttachThreadInput to share the input queue with the current
       foreground thread, which satisfies the Win32 focus-ownership check.
    3. Restore ZERO if minimized (SW_RESTORE), then call SetForegroundWindow.
       Window size and position are preserved exactly as the user left them.
    4. Detach the input queue and restore the original lock timeout.

    Returns True if the ZERO window was found, False otherwise.
    """
    hwnd = get_zero_window()
    if not hwnd:
        logger.warning("force_focus_zero_window: ZERO window not found.")
        return False

    u32    = _u32()
    kernel = ctypes.windll.kernel32

    # -- 1. Unlock the foreground for this process --------------------------
    # SPI_SETFOREGROUNDLOCKTIMEOUT = 0x2001
    old_timeout = ctypes.c_uint(0)
    u32.SystemParametersInfoW(0x2000, 0, ctypes.byref(old_timeout), 0)  # GET
    u32.SystemParametersInfoW(0x2001, 0, ctypes.c_void_p(0), 0)          # SET to 0

    # -- 2. Attach to the foreground thread's input queue -------------------
    fg_hwnd   = u32.GetForegroundWindow()
    fg_thread = u32.GetWindowThreadProcessId(fg_hwnd, None)
    my_thread = kernel.GetCurrentThreadId()
    attached  = False
    if fg_thread and fg_thread != my_thread:
        attached = bool(u32.AttachThreadInput(my_thread, fg_thread, True))

    try:
        # -- 3. Simulate an Alt key event — Windows uses this as an
        #       additional foreground-lock bypass gate.
        VK_MENU   = 0x12
        KEYEVENTF_KEYUP = 0x0002
        u32.keybd_event(VK_MENU, 0, 0, 0)                   # Alt down
        u32.keybd_event(VK_MENU, 0, KEYEVENTF_KEYUP, 0)     # Alt up

        # -- 4. Restore only if minimized, then bring to foreground.
        #       IsIconic() returns non-zero when the window is minimized.
        #       If ZERO is not minimized, skip ShowWindow entirely so
        #       the current size and position are never touched.
        if u32.IsIconic(hwnd):
            u32.ShowWindow(hwnd, SW_RESTORE)
        u32.SetForegroundWindow(hwnd)
        u32.BringWindowToTop(hwnd)
    finally:
        if attached:
            u32.AttachThreadInput(my_thread, fg_thread, False)
        # Restore original timeout
        u32.SystemParametersInfoW(0x2001, 0, ctypes.c_void_p(old_timeout.value), 0)

    logger.info("force_focus_zero_window: ZERO brought to foreground.")
    return True

def enforce_single_instance():
    """
    Checks if another ZERO window already exists.
    If so, focuses it and exits the current process immediately.

    Windows owned by this process or by its own terminal window are ignored —
    otherwise a relaunch in the same terminal would find the title ZERO itself
    set and exit silently.
    """
    hwnd = get_zero_window()
    if not hwnd:
        return

    if _is_own_window(hwnd):
        logger.debug("enforce_single_instance: matched our own terminal window; continuing.")
        return

    logger.info("Another instance found. Focusing it and exiting.")
    print("ZERO is already running in another window — bringing it to the front.")
    focus_zero_window()
    sys.exit(0)

# ---------------------------------------------------------------------------
# Application window focus + maximize
# ---------------------------------------------------------------------------

_EnumWindowsProc = ctypes.WINFUNCTYPE(
    ctypes.c_bool, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)
)

def _find_window_by_name(normalized_target: str):
    """
    Enumerates all visible top-level windows and returns the first HWND whose
    normalized title contains *normalized_target*.  Returns None if not found.
    """
    u32 = _u32()
    found = [None]

    def _cb(hwnd, lParam):
        if u32.IsWindowVisible(hwnd):
            title = _get_window_title(hwnd)
            if title and normalized_target in normalize_name(title):
                found[0] = hwnd
                return False   # stop enumeration
        return True

    u32.EnumWindows(_EnumWindowsProc(_cb), 0)
    return found[0]


def focus_existing_app(app_name: str) -> bool:
    """
    Searches all visible top-level windows for one whose title contains
    *app_name* (normalized).  If found:
      • Restores the window if minimized.
      • Brings it to the foreground.
      • Maximizes it.
    Returns True on success, False if no matching window was found.
    """
    normalized_target = normalize_name(app_name)
    if not normalized_target:
        return False

    hwnd = _find_window_by_name(normalized_target)
    if hwnd:
        logger.info(f"Found existing window for '{app_name}' (hwnd={hwnd}). Focusing & maximizing.")
        try:
            _maximize_hwnd(hwnd)
        except Exception as e:
            logger.warning(f"Could not maximize window for '{app_name}': {e}")
            # Graceful fallback — at least restore and foreground
            try:
                _u32().ShowWindow(hwnd, SW_RESTORE)
                _u32().SetForegroundWindow(hwnd)
            except Exception:
                pass
        return True

    return False


def wait_and_maximize_new_window(app_name: str,
                                  timeout: float = 15.0,
                                  poll_interval: float = 0.3) -> bool:
    """
    Polls for a new top-level window whose title contains *app_name*.
    Once found, maximizes and foregrounds it.

    Called after launching a fresh process so the window is presented
    maximized instead of in whatever default size the app uses.

    Parameters
    ----------
    app_name      : The display name to match against window titles.
    timeout       : Maximum seconds to wait for the window to appear.
    poll_interval : How often (seconds) to check for the window.

    Returns True if a window was found and maximized, False on timeout.
    """
    normalized_target = normalize_name(app_name)
    if not normalized_target:
        return False

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        hwnd = _find_window_by_name(normalized_target)
        if hwnd:
            logger.info(f"New window for '{app_name}' detected (hwnd={hwnd}). Maximizing.")
            try:
                _maximize_hwnd(hwnd)
                return True
            except Exception as e:
                logger.warning(f"Could not maximize new window for '{app_name}': {e}")
                return False
        time.sleep(poll_interval)

    logger.warning(f"wait_and_maximize_new_window: timed out waiting for '{app_name}' window.")
    return False
