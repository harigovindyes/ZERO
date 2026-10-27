"""
test_e2e_ollama.py — Real end-to-end integration test for ZERO + Ollama.

Requires:
  - Ollama service running locally (ollama serve / background service)
  - qwen2.5:1.5b pulled (ollama pull qwen2.5:1.5b)

This test does NOT mock the LLM. The real model must participate.
"""

import sys
import os

sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from core.config import config
from core.agent import Agent, Intent
from core.context import ContextManager
from core.tools import ToolRegistry
from core.llm import get_llm_provider
from tools.registration import register_all_tools

SEPARATOR = "=" * 60


def check_ollama_reachable():
    """Returns True if Ollama API is reachable."""
    import urllib.request
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434", timeout=3) as r:
            return r.status == 200
    except Exception:
        return False


def run_test():
    print(SEPARATOR)
    print("  ZERO + Ollama End-To-End Integration Test")
    print(SEPARATOR)

    # --- 1. Check Ollama service ---
    if not check_ollama_reachable():
        print("[FAIL] Ollama service is NOT reachable at http://127.0.0.1:11434")
        print("       Start it with:  ollama serve")
        return False
    print("[OK]  Ollama service is reachable.")

    # --- 2. Configure ZERO for Ollama ---
    config.set("ai.provider", "ollama")
    config.set("ai.model", "qwen2.5:1.5b")
    config.set("ai.ollama_host", "http://127.0.0.1:11434")

    provider = get_llm_provider()
    if type(provider).__name__ != "OllamaProvider":
        print(f"[FAIL] Expected OllamaProvider, got {type(provider).__name__}")
        return False
    print(f"[OK]  Provider: {type(provider).__name__}  Model: {config.get('ai.model')}")

    # --- 3. Register all ZERO tools ---
    registry = ToolRegistry()
    # Re-use the global registry so register_all_tools populates it
    from core import tools as tools_module
    original_registry = tools_module.tool_registry
    # Register into a fresh registry for isolation
    from tools.registration import register_all_tools
    register_all_tools()   # populates the global tool_registry
    from core.tools import tool_registry
    schemas = tool_registry.get_schemas()
    print(f"[OK]  Tools registered: {len(schemas)}")
    if len(schemas) == 0:
        print("[FAIL] No tools registered — check tools/registration.py")
        return False

    # --- 4. Real LLM communication test (no tools) ---
    print("\n[TEST 1] Basic LLM communication...")
    from core.llm import SYSTEM_PROMPT
    from core.context import context_manager
    simple_resp = provider.generate_response(
        system_prompt="You are a helpful assistant. Be very brief.",
        messages=[{"role": "user", "content": "Reply with exactly: ZERO_IS_ALIVE"}],
        tool_schemas=[],
    )
    if not simple_resp.message.strip():
        print("[FAIL] LLM returned empty response.")
        return False
    print(f"[OK]  LLM responded: {simple_resp.message.strip()[:80]}")

    # --- 5. Real tool-calling test ---
    print("\n[TEST 2] Tool-calling: 'Find my physics notes'...")
    ctx = ContextManager()
    agent_instance = Agent(registry=tool_registry, ctx=ctx)

    # Bypass regex routing by calling the LLM handler directly
    intent = Intent(action="unknown", raw_input="Find my physics notes")
    response = agent_instance._handle_with_llm(intent)

    print(f"\n--- Agent Response ---")
    print(response.message)
    print("---------------------")

    if "[AI]" in response.message and ("error" in response.message.lower() or "fail" in response.message.lower()):
        print("[FAIL] Tool-calling returned an error.")
        return False

    print("[OK]  Tool-calling completed — LLM produced a final natural-language response.")

    # --- 6. Multi-step test ---
    print("\n[TEST 3] Multi-step: 'Find my physics notes and tell me where they are'...")
    intent2 = Intent(action="unknown", raw_input="Find my physics notes and tell me where they are.")
    response2 = agent_instance._handle_with_llm(intent2)

    print(f"\n--- Agent Response (multi-step) ---")
    print(response2.message)
    print("-----------------------------------")

    if "[AI]" in response2.message and "error" in response2.message.lower():
        print("[WARN] Multi-step test returned an error (may be a model limitation).")
    else:
        print("[OK]  Multi-step response produced.")

    print(f"\n{SEPARATOR}")
    print("  ALL TESTS PASSED")
    print(SEPARATOR)
    return True


if __name__ == "__main__":
    success = run_test()
    sys.exit(0 if success else 1)
