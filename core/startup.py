"""
core/startup.py — Automatic service bootstrap for ZERO.

Ensures Ollama and Tavily are online before the GUI (or terminal) starts,
so the user never has to launch them separately.

Functions:
    ensure_services_online()  — call once at process start (from gui_main.py / main.py)
"""

from __future__ import annotations

import os
import subprocess
import threading
import time
import shutil
from pathlib import Path
from typing import Optional

import httpx

from core.config import config
from logger import logger, log_exception
from core.runtime_paths import log_dir


# --------------------------------------------------------------------------- #
# Ollama auto-start                                                           #
# --------------------------------------------------------------------------- #

_OLLAMA_HOST = config.get("ai.ollama_host", "http://127.0.0.1:11434")
_OLLAMA_MODEL = config.get("ai.model", "qwen2.5:1.5b")
_OLLAMA_START_TIMEOUT = 30.0   # seconds to wait for ollama serve to become ready

_LOGS_DIR = log_dir()
try:
    _LOGS_DIR.mkdir(parents=True, exist_ok=True)
except OSError:
    pass
_OLLAMA_LOG = _LOGS_DIR / "ollama-serve.log"


def discover_ollama_executable() -> Optional[str]:
    """Find Ollama through PATH or standard Windows installation locations."""
    configured = shutil.which("ollama")
    if configured:
        return configured

    candidates: list[Path] = []
    for env_name in ("LOCALAPPDATA", "PROGRAMFILES", "PROGRAMFILES(X86)", "USERPROFILE"):
        base = os.environ.get(env_name)
        if not base:
            continue
        base_path = Path(base)
        if env_name == "USERPROFILE":
            candidates.extend([
                base_path / "scoop" / "shims" / "ollama.exe",
                base_path / "AppData" / "Local" / "Programs" / "Ollama" / "ollama.exe",
            ])
        elif env_name == "LOCALAPPDATA":
            candidates.append(base_path / "Programs" / "Ollama" / "ollama.exe")
        else:
            candidates.append(base_path / "Ollama" / "ollama.exe")

    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def ollama_model_status(timeout: float = 3.0) -> tuple[bool, bool, str]:
    """Return (server_reachable, model_installed, detail) without downloads."""
    try:
        response = httpx.get(f"{_OLLAMA_HOST}/api/tags", timeout=timeout)
        if response.status_code != 200:
            return False, False, f"Ollama returned HTTP {response.status_code}"
        models = []
        try:
            models = [m.get("name", "") for m in response.json().get("models", [])]
        except Exception:
            pass
        model_base = _OLLAMA_MODEL.split(":")[0]
        installed = (
            _OLLAMA_MODEL in models
            or any(str(model).startswith(model_base + ":") for model in models)
        )
        if installed:
            return True, True, f"Model '{_OLLAMA_MODEL}' is installed."
        return True, False, f"Model '{_OLLAMA_MODEL}' is not installed."
    except Exception as exc:
        return False, False, f"Ollama server unavailable: {type(exc).__name__}: {exc}"


def _ollama_reachable(timeout: float = 2.0) -> bool:
    """Return True if the Ollama service is answering on its host."""
    try:
        r = httpx.get(f"{_OLLAMA_HOST}/api/tags", timeout=timeout)
        return r.status_code == 200
    except Exception:
        return False


def _start_ollama_serve() -> Optional[subprocess.Popen]:
    """
    Launch `ollama serve` as a background process.

    Returns the Popen handle (or None if the binary isn't found).
    Output is redirected to logs/ollama-serve.log for debugging.
    """
    executable = discover_ollama_executable()
    if not executable:
        logger.warning("Startup: Ollama executable was not found on PATH or in standard Windows locations.")
        return None

    try:
        try:
            log_file = open(_OLLAMA_LOG, "ab", buffering=0)
        except OSError as exc:
            logger.warning("Startup: Ollama log is inaccessible: %s", exc)
            log_file = open(os.devnull, "ab", buffering=0)
        # CREATE_NEW_PROCESS_GROUP lets the process survive after ZERO exits.
        # No DETACHED_PROCESS — that can prevent ollama serve from binding.
        proc = subprocess.Popen(
            [executable, "serve"],
            stdout=log_file,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP,
        )
        try:
            log_file.close()
        except Exception:
            pass
        logger.info("Startup: launched 'ollama serve' (PID %d).", proc.pid)
        return proc
    except FileNotFoundError:
        logger.warning("Startup: 'ollama' executable not found on PATH.")
        return None
    except Exception as e:
        log_exception(e, component="startup", stage="ollama_serve_launch")
        return None


def _wait_for_ollama(proc: Optional[subprocess.Popen]) -> bool:
    """Poll until Ollama answers, up to _OLLAMA_START_TIMEOUT seconds."""
    deadline = time.monotonic() + _OLLAMA_START_TIMEOUT
    while time.monotonic() < deadline:
        if _ollama_reachable(timeout=1.0):
            logger.info("Startup: Ollama is reachable at %s.", _OLLAMA_HOST)
            return True
        if proc is not None and proc.poll() is not None:
            logger.warning("Startup: 'ollama serve' exited with code %s.", proc.returncode)
            break
        time.sleep(0.5)
    return False


def _ensure_model_installed() -> bool:
    """Check model presence. Never pull or download a model automatically."""
    reachable, installed, detail = ollama_model_status()
    if reachable and installed:
        logger.info("Startup: %s", detail)
        return True
    if reachable:
        logger.warning(
            "Startup: %s Install it explicitly with: ollama pull %s",
            detail,
            _OLLAMA_MODEL,
        )
    else:
        logger.warning("Startup: %s", detail)
    return False


def ensure_ollama_running() -> bool:
    """
    Ensure Ollama is reachable. Starts `ollama serve` in the background if needed.

    Returns True if Ollama is reachable (or was already running), False otherwise.
    Never raises — failures are logged and the GUI health check will report them.
    """
    if str(config.get("ai.provider", "none")).lower() != "ollama":
        return True

    if _ollama_reachable(timeout=1.0):
        logger.info("Startup: Ollama already running at %s.", _OLLAMA_HOST)
        _ensure_model_installed()
        return True

    logger.info("Startup: Ollama not reachable; attempting to start 'ollama serve'...")
    proc = _start_ollama_serve()
    if proc is None:
        return False

    ok = _wait_for_ollama(proc)
    if ok:
        _ensure_model_installed()
    return ok


# --------------------------------------------------------------------------- #
# Tavily API key setup                                                        #
# --------------------------------------------------------------------------- #

def setup_tavily_api_key() -> None:
    """
    Ensure TAVILY_API_KEY is in the environment for the web_search tool.

    Priority:
        1. Existing environment variable (highest — user explicitly set it)
        2. Config value `tavily.api_key` (persisted in %LOCALAPPDATA%\\ZERO\\config.json)

    Never overwrites an existing env var. Logs a hint if no key is found.
    """
    if os.environ.get("TAVILY_API_KEY"):
        logger.debug("Startup: TAVILY_API_KEY already set in environment.")
        return

    cfg_key = str(config.get("tavily.api_key", "")).strip()
    if cfg_key:
        os.environ["TAVILY_API_KEY"] = cfg_key
        logger.info("Startup: TAVILY_API_KEY loaded from ZERO config.")
    else:
        logger.info(
            "Startup: No TAVILY_API_KEY found. Web search will fall back to DuckDuckGo. "
            "Set it in %LOCALAPPDATA%\\ZERO\\config.json under tavily.api_key, or as a "
            "TAVILY_API_KEY environment variable, for Tavily-powered search."
        )


# --------------------------------------------------------------------------- #
# Public entry point                                                          #
# --------------------------------------------------------------------------- #

def ensure_services_online() -> None:
    """
    Call once at process start (before launching GUI or terminal REPL).

    Starts Ollama if needed and wires up the Tavily API key.
    Waits for Ollama to be ready (up to 30s) before returning so the GUI
    doesn't report it as offline on launch. All failures are non-fatal.
    """
    # Start Tavily setup immediately (fast, no blocking)
    setup_tavily_api_key()

    # Start Ollama bootstrap in a background thread
    def _start_ollama():
        try:
            ensure_ollama_running()
        except Exception as e:
            log_exception(e, component="startup", stage="ollama_thread")

    t1 = threading.Thread(target=_start_ollama, name="zero-ollama-bootstrap", daemon=True)
    t1.start()

    # Wait up to 30 seconds for Ollama to become reachable so the GUI
    # doesn't show an "Ollama unavailable" error on first launch.
    if str(config.get("ai.provider", "none")).lower() == "ollama":
        deadline = time.monotonic() + _OLLAMA_START_TIMEOUT
        while time.monotonic() < deadline:
            if _ollama_reachable(timeout=1.0):
                logger.info("Startup: Ollama confirmed online before GUI launch.")
                break
            time.sleep(0.5)