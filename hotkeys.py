import keyboard
import threading
from window_manager import force_focus_zero_window
from logger import logger

def hotkey_callback():
    """Called when the global hotkey (Ctrl+Space) is pressed."""
    logger.info("Global hotkey (CTRL+SPACE) activated. Forcing window to foreground.")
    force_focus_zero_window()

def start_hotkey_listener():
    """
    Starts the global hotkey listener in a background daemon thread.
    This ensures it runs concurrently and stops when main.py exits.
    """
    def listener():
        try:
            keyboard.add_hotkey('ctrl+space', hotkey_callback)
            # wait() blocks this thread indefinitely until keyboard unhooks
            keyboard.wait()
        except Exception as e:
            logger.error(f"Hotkey listener failed: {e}")

    thread = threading.Thread(target=listener, daemon=True)
    thread.start()
