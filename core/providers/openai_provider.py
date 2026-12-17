"""
core/providers/openai_provider.py — OpenAI API implementation for ZERO.
"""
import os
import json
from typing import Any, List, Dict
from openai import OpenAI
from openai.types.chat import ChatCompletionMessageToolCall

from core.llm import LLMProvider
from core.agent import AgentResponse
from core.tools import tool_registry, ToolResultStatus
from core.config import config
from logger import logger

class OpenAIProvider(LLMProvider):
    def __init__(self):
        # 1. Prefer environment variable ZERO_API_KEY
        # 2. Fall back to config.json
        api_key = os.environ.get("ZERO_API_KEY")
        if not api_key:
            api_key = config.get("ai.api_key")
            
        if not api_key or api_key == "YOUR_API_KEY":
            raise ValueError("OpenAI API key not found. Please set ZERO_API_KEY environment variable.")
            
        self.client = OpenAI(api_key=api_key)
        self.model = config.get("ai.model", "gpt-4o")

    def _convert_schema_to_openai(self, schemas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Converts ZERO tool schemas into OpenAI function calling format."""
        tools = []
        for s in schemas:
            props = {}
            required = []
            params = s.get("parameters", {})
            if isinstance(params, dict):
                for pname, pdef in params.get("properties", {}).items():
                    props[pname] = {
                        "type": pdef.get("type", "string"),
                        "description": pdef.get("description", ""),
                    }
                required = list(params.get("required", []))
            elif isinstance(params, list):
                for p in params:
                    props[p["name"]] = {
                        "type": p["type"],
                        "description": p["description"]
                    }
                    if p.get("required", False):
                        required.append(p["name"])
            
            tools.append({
                "type": "function",
                "function": {
                    "name": s["name"],
                    "description": s["description"],
                    "parameters": {
                        "type": "object",
                        "properties": props,
                        "required": required
                    }
                }
            })
        return tools

    def generate_response(self, system_prompt: str, messages: List[Dict[str, Any]], tool_schemas: List[Dict[str, Any]]) -> AgentResponse:
        """
        Sends the request to OpenAI.
        If the model decides to call a tool, we execute it and return the result to the model.
        """
        openai_tools = self._convert_schema_to_openai(tool_schemas)
        
        oai_messages = [{"role": "system", "content": system_prompt}]
        for m in messages:
            oai_messages.append({"role": m["role"], "content": m["content"]})
            
        # Attach any images currently in the vision manager
        from core.vision import vision_manager
        if vision_manager.has_images:
            images = vision_manager.get_and_clear_images()
            last_msg = oai_messages[-1]
            if isinstance(last_msg["content"], str):
                # Convert string content to list of parts
                new_content = [{"type": "text", "text": last_msg["content"]}]
                for img in images:
                    b64 = img.to_base64()
                    if b64:
                        new_content.append({
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64}"}
                        })
                last_msg["content"] = new_content

        try:
            # Step 1: Call the model
            logger.info(f"OpenAI: Sending request to {self.model}")
            response = self.client.chat.completions.create(
                model=self.model,
                messages=oai_messages,
                tools=openai_tools,
                tool_choice="auto",
            )
            
            message = response.choices[0].message
            
            # Step 2: Did the model call a tool?
            if message.tool_calls:
                # We will handle one tool call for this test (can be expanded to parallel)
                tool_call = message.tool_calls[0]
                tool_name = tool_call.function.name
                raw_args = tool_call.function.arguments
                if raw_args is None:
                    tool_args = {}
                elif isinstance(raw_args, dict):
                    tool_args = raw_args
                elif isinstance(raw_args, str):
                    raw_args = raw_args.strip()
                    if not raw_args:
                        tool_args = {}
                    else:
                        try:
                            parsed = json.loads(raw_args)
                            tool_args = parsed if isinstance(parsed, dict) else {}
                        except (json.JSONDecodeError, ValueError):
                            tool_args = {}
                else:
                    tool_args = {}
                
                logger.info(f"OpenAI: Selected tool '{tool_name}' with args {tool_args}")
                
                # Execute the tool via our registry
                tool_result = tool_registry.execute_tool(tool_name, tool_args)
                
                # Step 3: Return the tool result back to the model
                oai_messages.append(message)  # Append assistant message with tool_calls
                
                tool_result_str = str(tool_result.data) if tool_result.status == ToolResultStatus.SUCCESS else str(tool_result.message)
                
                oai_messages.append({
                    "role": "tool",
                    "tool_call_id": tool_call.id,
                    "content": tool_result_str
                })
                
                logger.info("OpenAI: Sending tool result back for final response")
                final_response = self.client.chat.completions.create(
                    model=self.model,
                    messages=oai_messages,
                )
                
                final_text = final_response.choices[0].message.content
                return AgentResponse(message=final_text, should_continue=True)
            else:
                # No tool called, just a natural response
                return AgentResponse(message=message.content, should_continue=True)
                
        except Exception as e:
            logger.error(f"OpenAI Provider Error: {e}")
            return AgentResponse(message=f"AI Error: {e}", should_continue=True)
