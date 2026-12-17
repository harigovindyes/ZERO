from logger import (log_startup, log_shutdown, log_command, log_error,
                    log_exception, log_path, logger)
from terminal import (
    display_welcome_banner, get_user_input, clear_screen,
    Spinner, C_BOLD, C_CYAN, C_DIM, C_GREEN, C_YELLOW, C_RED, C_BLUE,
    C_MAG, C_RESET, C_WHITE, success, warning, error, info,
    box, kv, progress_bar, strip,
)
from parser import parse_command
from executor import execute_command
from window_manager import enforce_single_instance
from hotkeys import start_hotkey_listener
from core.agent import agent
from tools.registration import register_all_tools
from core.config import config
from core.voice import voice_manager
from core.perf import format_summary
import traceback
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import httpx


def configure_console():
    """
    Makes stdout/stderr UTF-8 safe on Windows consoles.

    ZERO prints ✓ and emoji. On a cp1252 console that raised
    UnicodeEncodeError — which surfaced to the user as the generic
    "An internal error occurred" message and aborted the turn.
    """
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass


# Spinner is imported from terminal.py (enhanced ANSI version)


def finalize_agent_display(stream_state: dict, spinner: Spinner) -> None:
    """
    Finalize the terminal display after an agent response has finished.

    If streaming never started, the spinner is still running (showing
    "Thinking...") and must be stopped cleanly so the subsequent response
    message can be printed on a fresh line.

    If streaming already started, the ``on_token`` callback stopped the
    spinner and printed the assistant's response in place (without a trailing
    newline). We must NOT call ``spinner.stop()`` here, because it writes
    ``\\r`` + spaces + ``\\r``, which overwrites the response line with blank
    spaces and makes the response disappear from the terminal. Only end the
    current line so the next prompt starts on a new line.
    """
    if not stream_state.get("started", False):
        spinner.stop()
    else:
        sys.stdout.write("\n")
        sys.stdout.flush()


def format_cli_response(response) -> str:
    """Keep normal CLI answers clean and render sources only when requested."""
    message = getattr(response, "message", "") or ""
    sources = getattr(response, "sources", [])
    if not getattr(response, "sources_requested", False) or not sources:
        return message
    from core.web_intelligence import format_sources_text
    sources_text = format_sources_text(sources)
    # Colour the source list header lines for readability
    coloured = []
    for line in sources_text.splitlines():
        if line.strip().startswith(("Sources", "SOURCE", "Verified", "VERIFIED")):
            coloured.append(f"{C_CYAN}{C_BOLD}{line}{C_RESET}")
        elif line.strip().startswith(("-", "•", "[")):
            coloured.append(f"{C_DIM}{line}{C_RESET}")
        else:
            coloured.append(line)
    return f"{message}\n\n{C_CYAN}╔═ Verified sources ════════════════════════════════════╗{C_RESET}\n" + \
           "\n".join(coloured) + \
           f"\n{C_CYAN}╚═══════════════════════════════════════════════════════╝{C_RESET}".strip()


def check_ollama_health():
    """
    Checks that Ollama and the configured model are available.

    Fails fast (2s connect timeout) with an actionable message, and never
    blocks the REPL for long — an unavailable service must not hang ZERO.
    """
    provider_name = str(config.get("ai.provider", "none")).lower()
    if provider_name != "ollama":
        return True, ""

    try:
        from core.llm import get_llm_provider
        provider = get_llm_provider()
        ok, message = provider.check_health()
    except Exception as e:
        log_exception(e, component="main", stage="ollama_health_check")
        ok, message = False, f"Could not check Ollama: {e}"

    if ok:
        logger.info("Ollama health check passed.")
    else:
        print(f"\n{warning(message)}\n")
        logger.warning(f"Ollama health check failed: {message}")
    return ok, message


def warm_up_ai():
    """
    Loads the local model in the background so the first message does not pay
    the multi-second model load cost on this hardware.

    Bounded by design: one daemon thread, one request, no polling, no retries.
    """
    if str(config.get("ai.provider", "none")).lower() != "ollama":
        return
    if not config.get("ai.preload_model", True):
        return

    def _warm_up():
        try:
            from core.llm import get_llm_provider
            provider = get_llm_provider()
            if hasattr(provider, "preload"):
                provider.preload()
        except Exception as e:                                   # never fatal
            logger.debug(f"Model warm-up skipped: {e}")

    threading.Thread(target=_warm_up, name="zero-model-warmup", daemon=True).start()

def main():
    """
    The main entry point for the ZERO assistant.
    Initializes the environment and runs the main command loop.
    """
    # 0. Make console output Unicode-safe before anything prints
    configure_console()

    # 1. Enforce single instance before anything else
    enforce_single_instance()

    # 2. Log startup
    log_startup()

    # 3. Display the initial welcome banner and set title
    display_welcome_banner()

    # 4. Start background hotkey listener
    start_hotkey_listener()
    
    # 5. Start building application index in background
    from app_launcher import start_app_indexer
    start_app_indexer()

    # 6. Register tools for the agent
    register_all_tools()

    # 7. Configure Voice; failures must not prevent the CLI from running.
    from core.voice import configure_desktop_voice
    _voice_ok, _voice_failures = configure_desktop_voice()
    for failure in _voice_failures:
        logger.warning("CLI: Voice initialization failed: %s", failure)

    # 8. Perform health check (fast; a missing Ollama never hangs the REPL)
    check_ollama_health()

    # 9. Warm the local model in the background so the first reply is fast
    warm_up_ai()

    # One long-lived worker thread instead of a new thread pool per request.
    # Keeps the REPL responsive and gives a future desktop UI a single place to
    # dispatch work without freezing.
    worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="zero-agent")

    # 10. Main REPL (Read-Eval-Print Loop)
    running = True
    while running:
        try:
            # Get raw input from user
            raw_input = get_user_input()
            
            # Handle special top-level commands
            if raw_input.strip() == "/voice":
                print("\n[Voice Mode Activated]")
                transcribed = voice_manager.listen()
                if not transcribed:
                    continue
                print(f"You said: {transcribed}")
                raw_input = transcribed
                
            # Log the entered command if it's not completely empty
            if raw_input.strip():
                log_command(raw_input)
            
            # Process input through the central Agent
            spinner = Spinner()
            spinner.start()

            # Streaming state: once the first token arrives the spinner is
            # replaced by the answer itself, and the final message is not
            # printed a second time.
            stream_state = {"started": False}
            lock = threading.Lock()

            def status_callback(msg: str):
                with lock:
                    if not stream_state["started"]:
                        spinner.update_message(msg)

            def on_token(token: str):
                with lock:
                    if not stream_state["started"]:
                        stream_state["started"] = True
                        spinner.stop()
                        sys.stdout.write(f"\n{C_CYAN}{C_BOLD}ZERO:{C_RESET}\n")
                        sys.stdout.flush()
                    sys.stdout.write(token)
                    sys.stdout.flush()

            try:
                future = worker.submit(agent.process_input, raw_input,
                                       status_callback, on_token)
                response = future.result()
            finally:
                finalize_agent_display(stream_state, spinner)

            # Handle the agent's response
            if response.special == "legacy":
                # Fallback to the old executor for backward compatibility
                running = execute_command(response.data)
            elif response.special == "confirm":
                # Ask user for confirmation
                print(f"\n{C_YELLOW}{response.message}{C_RESET}")
                confirm = input(f"{C_YELLOW}Proceed? (y/N): {C_RESET}").strip().lower()
                if confirm == 'y':
                    # Continue execution of the intended tool
                    tool_name = response.data["tool_name"]
                    params = response.data["params"]
                    from core.tools import tool_registry
                    exec_result = tool_registry.execute_tool(tool_name, params)
                    if not exec_result.success:
                        print(f"\n{error(exec_result.error or exec_result.message)}\n")
                else:
                    print(f"\n{C_YELLOW}Action cancelled.{C_RESET}\n")
                running = response.should_continue
            else:
                # Handle standard built-in commands intercepted by the agent
                if response.special == "clear":
                    clear_screen()
                elif not response.silent and response.message:
                    # Some standard messages like help/about might be intercepted
                    if response.message == "__HELP__":
                        from commands import help_command
                        help_command()
                    elif response.message == "__ABOUT__":
                        from commands import about_command
                        about_command()
                    elif response.message == "__REFRESH__":
                        from commands import refresh_apps_command
                        refresh_apps_command()
                    elif response.message == "__SHOW_MORE__":
                        from commands import show_more_command
                        show_more_command()
                    elif not stream_state["started"]:
                        cli_message = format_cli_response(response)
                        print(f"\n{C_WHITE}{cli_message}{C_RESET}\n")
                        # Speak if voice is enabled and it's a real message
                        if config.get("voice.tts_enabled", True):
                            voice_manager.speak(response.message)
                    elif response.streamed and config.get("voice.tts_enabled", True):
                        # The text already reached the terminal token by token.
                        voice_manager.speak(response.message)
                        
                running = response.should_continue

            # Optional timing summary — disabled by default, never noisy.
            if config.get("ui.show_timing", False) and getattr(response, "perf", None):
                print(f"  [timing] {response.perf.summary()}")
            
        except (KeyboardInterrupt, EOFError):
            print("\n")
            running = False
        except Exception as e:
            # Catch unexpected exceptions to avoid crashing the whole assistant.
            # The full diagnostic record (exception type, message, component,
            # request stage, traceback) goes to the log; the user sees the
            # exception type instead of an unhelpful generic message.
            path = log_exception(e, component="main", stage="repl_loop")
            print(f"\n{error(f'An internal error occurred ({type(e).__name__}: {e})')}")
            print(f"{C_DIM}Details were written to {path}{C_RESET}\n")

    worker.shutdown(wait=False)

    # 11. Log shutdown before exiting
    log_shutdown()

if __name__ == "__main__":
    main()
