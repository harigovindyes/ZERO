"""
gui_main.py — Desktop GUI entry point for ZERO v0.7.

Usage:
    python gui_main.py        # launch the JARVIS desktop interface
    python main.py            # launch the original terminal REPL

Both share the same AI engine, tools, config, and conversation context.
"""

import sys
import os

# Ensure the project root is on sys.path
_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

from logger import log_startup, log_shutdown, logger


def main():
    log_startup()
    logger.info("GUI: Launching ZERO desktop interface (v0.7).")

    try:
        from gui.app import launch
        launch()
    except Exception as e:
        logger.exception("GUI: Fatal error during launch.")
        print(f"\n[ZERO GUI] Fatal error: {e}")
        print("Falling back to terminal mode. Run: python main.py")
        sys.exit(1)
    finally:
        log_shutdown()


if __name__ == "__main__":
    main()
