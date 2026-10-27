import sys
import os
from version import VERSION

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError):
    pass

def display_welcome_banner():
    """Displays the welcome banner for ZERO and sets the terminal title."""
    os.system(f"title ZERO v{VERSION}")
    print("=================================================")
    print(f"                 ZERO v{VERSION}")
    print("=================================================")
    print()
    print("Welcome to ZERO!")
    print()
    print('Type "help" to see available commands.')
    print()

def get_user_input() -> str:
    """
    Displays the prompt and gets user input.
    Returns the stripped input string.
    """
    try:
        user_input = input("Zero > ")
        return user_input.strip()
    except (KeyboardInterrupt, EOFError):
        # Handle Ctrl+C or Ctrl+D gracefully as an exit request
        print()
        return "exit"

def clear_screen():
    """Clears the terminal screen. Optimized for Windows compatibility."""
    os.system('cls' if os.name == 'nt' else 'clear')
