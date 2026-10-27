"""
test_e2e_openai.py — Real end-to-end test for ZERO with OpenAI.

Requires ZERO_API_KEY environment variable.
"""

import sys
import os
import json

# Adjust path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from core.config import config
from core.agent import Agent, Intent
from core.context import context_manager
from core.tools import tool_registry
from core.llm import get_llm_provider

def run_test():
    print("========================================")
    print(" ZERO End-To-End LLM Tool Calling Test")
    print("========================================")
    
    # 1. Check API Key
    api_key = os.environ.get("ZERO_API_KEY")
    if not api_key:
        print("[ERROR] ZERO_API_KEY environment variable is not set.")
        print("   Cannot perform real LLM test without credentials.")
        return False
        
    print("[OK] API Key found in environment.")
    
    # 2. Configure for OpenAI
    config.set("ai.provider", "openai")
    config.set("ai.model", "gpt-4o-mini") # Use mini for faster testing if available
    
    provider = get_llm_provider()
    
    if type(provider).__name__ == "DummyLLMProvider":
        print("[ERROR] Failed to instantiate OpenAIProvider. Is openai installed?")
        return False
        
    print(f"[OK] LLM Provider configured: {type(provider).__name__}")
    
    # 3. Setup Agent
    agent = Agent(registry=tool_registry, ctx=context_manager)
    print("[OK] Agent and Tool Registry initialized.")
    print(f"   Registered Tools: {list(tool_registry._tools.keys())}")
    
    # 4. Trigger ambiguous intent (bypassing regex)
    # The regex for 'find my physics notes' might get intercepted by standard parser,
    # so we will bypass it and directly call the LLM route to ensure LLM tool calling.
    
    # Let's see if we can just pass a string that goes straight to LLM.
    test_query = "Please search my files and find my physics notes."
    intent = Intent(action="unknown", raw_input=test_query)
    
    print(f"\nUser Request: '{test_query}'")
    print("Routing to LLM for planning and execution...\n")
    
    try:
        response = agent._handle_with_llm(intent)
        print("\n========================================")
        print("Final LLM Response:")
        print(response.message)
        print("========================================")
        return True
    except Exception as e:
        print(f"\n[ERROR] during LLM execution: {e}")
        return False

if __name__ == "__main__":
    success = run_test()
    sys.exit(0 if success else 1)
