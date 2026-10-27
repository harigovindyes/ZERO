"""
test_ollama_provider.py — Tests for the Ollama LLM provider.
"""
import sys
import os
import unittest
from unittest.mock import patch, MagicMock

# Adjust path
sys.path.insert(0, os.path.abspath(os.path.dirname(__file__)))

from core.providers.ollama_provider import OllamaProvider
from core.llm import get_llm_provider
from core.config import config
from core.agent import AgentResponse
import ollama
from httpx import ConnectError

class TestOllamaProvider(unittest.TestCase):
    def setUp(self):
        config.set("ai.provider", "ollama")
        config.set("ai.model", "qwen2.5:1.5b")
        config.set("ai.ollama_host", "http://127.0.0.1:11434")

    def test_factory_returns_ollama(self):
        provider = get_llm_provider()
        self.assertEqual(type(provider).__name__, "OllamaProvider")
        
    def test_schema_conversion(self):
        provider = OllamaProvider()
        # Use the real schema format that ToolRegistry emits
        test_schemas = [
            {
                "name": "my_tool",
                "description": "Does a thing",
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "The search query"}
                    },
                    "required": ["query"]
                }
            }
        ]
        
        converted = provider._convert_schema_to_ollama(test_schemas)
        self.assertEqual(len(converted), 1)
        self.assertEqual(converted[0]["type"], "function")
        self.assertEqual(converted[0]["function"]["name"], "my_tool")
        self.assertIn("query", converted[0]["function"]["parameters"]["properties"])
        self.assertIn("query", converted[0]["function"]["parameters"]["required"])

    @patch('ollama.Client.chat')
    def test_graceful_missing_service(self, mock_chat):
        # Simulate ConnectError from httpx when Ollama is not running
        mock_chat.side_effect = ConnectError("Connection refused")
        
        provider = OllamaProvider()
        resp = provider.generate_response("System prompt", [{"role": "user", "content": "hello"}], [])
        
        self.assertTrue(resp.should_continue)
        self.assertIn("Cannot reach the Ollama service", resp.message)

    @patch('ollama.Client.chat')
    def test_graceful_missing_model(self, mock_chat):
        # Simulate ResponseError when model is missing (HTTP 404)
        mock_response = MagicMock()
        mock_response.status_code = 404
        mock_chat.side_effect = ollama.ResponseError("model not found", status_code=404)
        
        provider = OllamaProvider()
        resp = provider.generate_response("System prompt", [{"role": "user", "content": "hello"}], [])
        
        self.assertTrue(resp.should_continue)
        self.assertIn("qwen2.5:1.5b", resp.message)
        self.assertIn("not installed", resp.message)


if __name__ == "__main__":
    unittest.main()
