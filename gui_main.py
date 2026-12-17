"""
gui_main.py — Desktop GUI entry point for ZERO v0.9 "Neon Void".

Launch options:
    python gui_main.py        # modern Neon Void GUI (default)
    python main.py            # original terminal REPL

Both share the same AI engine, tools, config, and conversation context.
"""

import sys
import os

# Ensure the project root is on sys.path
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from logger import log_startup, log_shutdown, logger
from version import VERSION
from core.single_instance import SingleInstanceGuard
from window_manager import focus_zero_window


def main():
    guard = SingleInstanceGuard()
    if not guard.acquire():
        logger.warning("GUI: another ZERO GUI instance is already running.")
        focus_zero_window()
        return

    log_startup()
    logger.info(f"GUI: Launching ZERO desktop interface (v{VERSION}).")

    # --- Auto-start Ollama and configure Tavily before launching the GUI ---
    try:
        from core.startup import ensure_services_online
        ensure_services_online()
    except Exception as e:
        logger.exception("GUI: Failed to bootstrap services.")
        print(f"\n[ZERO GUI] Service bootstrap warning: {e}")

    try:
        # --- Gorgeous Neon Void GUI (default) ---
        from gui.app_gorgeous import launch as launch_gorgeous
        launch_gorgeous()
    except Exception as e:
        logger.exception("GUI: Fatal error during gorgeous GUI launch.")
        print(f"\n[ZERO GUI] Gorgeous UI unavailable: {e}")
        print("Falling back to classic GUI. Run: python -m gui.app")
        try:
            from gui.app import launch as launch_classic
            launch_classic()
        except Exception as e2:
            logger.exception("GUI: Classic GUI also failed.")
            print(f"\n[ZERO GUI] Fatal error: {e2}")
            print("Falling back to terminal mode. Run: python main.py")
            sys.exit(1)
    finally:
        log_shutdown()
        guard.release()


if __name__ == "__main__":
    main()
