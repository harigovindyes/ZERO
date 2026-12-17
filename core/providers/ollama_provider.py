"""
core/providers/ollama_provider.py — Local Ollama LLM implementation for ZERO.

Tested against ollama==0.6.2 / Ollama service v0.34.4.

Key SDK notes (learned from live testing):
  - client.chat() returns a ChatResponse object, NOT a dict.
  - Access fields via attributes: resp.message, resp.message.content, resp.message.tool_calls
  - tool_call.function.arguments is already a dict (not a JSON string).
  - To append the assistant tool-call message back to the conversation use resp.message.model_dump().
"""

import json
from typing import Any, List, Dict, Optional, Callable

import ollama
from httpx import ConnectError, ConnectTimeout, ReadTimeout, TimeoutException

from core.llm import LLMProvider
from core.agent import AgentResponse
from core.tools import tool_registry, ToolResultStatus
from core.config import config
from core.safety import requires_confirmation, format_confirmation_prompt
from logger import logger, log_exception


# --------------------------------------------------------------------------- #
# Helpers                                                                       #
# --------------------------------------------------------------------------- #

def _schema_to_ollama(schemas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Converts ZERO ToolRegistry schemas into Ollama/OpenAI function-calling format.

    The ToolRegistry already emits schemas where 'parameters' is a JSON Schema
    dict (with 'properties', 'required', etc.) — the same format Ollama expects.
    We just need to wrap it in the standard tool envelope.
    """
    tools = []
    for s in schemas:
        params = s.get("parameters", {"type": "object", "properties": {}, "required": []})
        # Remove any ZERO-specific keys the model doesn't need
        params.pop("safety_level", None)

        tools.append({
            "type": "function",
            "function": {
                "name": s["name"],
                "description": s["description"],
                "parameters": params,
            },
        })
    return tools


# --------------------------------------------------------------------------- #
# Provider                                                                       #
# --------------------------------------------------------------------------- #

class OllamaProvider(LLMProvider):
    """
    Connects ZERO to a locally running Ollama instance.

    No API key is required. Model and host are read from ZERO's config:
        ai.model        (default: qwen2.5:1.5b — fits in 8 GB RAM without a GPU)
        ai.ollama_host  (default: http://127.0.0.1:11434)

    Performance notes (v0.6.2):
      * One client per provider instance, and one provider per configuration —
        the client is never rebuilt per request.
      * Explicit ``keep_alive`` (default 30m) so the model is not unloaded after
        5 minutes idle; reloading costs several seconds on CPU-only hardware.
      * Localhost fails fast (2s connect timeout) so an unavailable Ollama
        reports a useful error instead of hanging.
      * Tool rounds are bounded and duplicate tool calls are not re-executed.
    """

    def __init__(self):
        self.model: str = config.get("ai.model", "qwen2.5:1.5b")
        self.host: str = config.get("ai.ollama_host", "http://127.0.0.1:11434")

        connect_timeout = float(config.get("ai.connect_timeout", 2.0) or 2.0)
        request_timeout = float(config.get("ai.request_timeout", 180.0) or 180.0)

        # Short connect timeout (localhost), generous read timeout (generation).
        # httpx is used by the ollama SDK, so we reuse its Timeout type.
        try:
            import httpx
            self._timeout = httpx.Timeout(
                connect=connect_timeout,
                read=request_timeout,
                write=request_timeout,
                pool=connect_timeout,
            )
        except Exception:                                    # pragma: no cover - defensive
            self._timeout = request_timeout

        self.client = ollama.Client(host=self.host, timeout=self._timeout)

        try:
            rounds = int(config.get("ai.max_tool_rounds", 4) or 4)
        except (TypeError, ValueError):
            rounds = 4
        self.max_tool_rounds = max(1, min(rounds, 8))

    # ------------------------------------------------------------------ #
    # Configuration / diagnostics                                          #
    # ------------------------------------------------------------------ #

    def _convert_schema_to_ollama(self, schemas: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Public wrapper kept for compatibility with existing tests."""
        return _schema_to_ollama(schemas)

    @property
    def keep_alive(self):
        """How long Ollama keeps the model loaded after a request."""
        return config.get("ai.keep_alive", "30m")

    @property
    def streaming_enabled(self) -> bool:
        return bool(config.get("ai.stream", True))

    def check_health(self, timeout: float = 2.0) -> tuple:
        """
        Fast, non-throwing availability check for the Ollama service and model.

        Returns (ok, message). Cached briefly to avoid repeated network probes.
        """
        import time as _time
        now = _time.monotonic()
        cached = getattr(self, "_health_cache", None)
        if cached is not None:
            cached_at, cached_result = cached
            if now - cached_at < 30.0:
                return cached_result
        try:
            import httpx
            response = httpx.get(f"{self.host}/api/tags", timeout=timeout)
        except Exception as e:
            result = (False, (
                f"Cannot reach the Ollama service at {self.host} "
                f"({type(e).__name__}). Start it with: ollama serve"
            ))
            self._health_cache = (now, result)
            return result

        if response.status_code != 200:
            result = (False, f"Ollama returned status {response.status_code}.")
            self._health_cache = (now, result)
            return result

        try:
            models = [m.get("name", "") for m in response.json().get("models", [])]
        except Exception:
            models = []

        model_base = self.model.split(":")[0]
        if self.model not in models and not any(m.startswith(model_base) for m in models):
            result = (False, (
                f"Model '{self.model}' is not installed. Run: ollama pull {self.model}"
            ))
            self._health_cache = (now, result)
            return result
        result = (True, "Ollama is ready.")
        self._health_cache = (now, result)
        return result

    def preload(self) -> bool:
        """
        Warms the model so the first real request does not pay the load cost.

        Bounded: one request, one token. Callers are expected to run this on a
        daemon thread. Never raises.
        """
        try:
            from core.config import config
            num_ctx = int(config.get("ai.num_ctx", 2048) or 2048)
            temperature = float(config.get("ai.temperature", 0.3) or 0.3)
        except Exception:
            num_ctx = 2048
            temperature = 0.3
        try:
            self.client.generate(
                model=self.model, prompt="", keep_alive=self.keep_alive,
                options={"num_predict": 1, "num_ctx": num_ctx, "temperature": temperature},
            )
            logger.info(f"Ollama: preloaded '{self.model}' (keep_alive={self.keep_alive}).")
            return True
        except Exception as e:
            logger.debug(f"Ollama: preload skipped: {e}")
            return False

    def generate_response(
        self,
        system_prompt: str,
        messages: List[Dict[str, Any]],
        tool_schemas: List[Dict[str, Any]],
        status_callback: Optional[Callable[[str], None]] = None,
        on_token: Optional[Callable[[str], None]] = None,
    ) -> AgentResponse:
        """
        Send a request to local Ollama.

        Execution loop:
            1. Call model → model may return a tool_call OR a plain text response.
            2. If tool_call: execute the ZERO tool, append result, call model again.
            3. Repeat up to ``ai.max_tool_rounds`` times.
            4. Return the final text response.

        Streaming:
            * With no tools attached the answer is streamed token by token
              through ``on_token`` (time to first token ≈ 150 ms).
            * With tools attached, rounds stay non-streamed so structured tool
              calls are detected reliably: qwen2.5 can emit a text preamble and
              a tool call in the same round, and printing that preamble would be
              wrong. The final round — once the tool budget is spent and tools
              can no longer be called — is streamed.

        ``on_token`` is optional; when it is None (headless or future UI caller)
        the same code path runs without emitting anything.
        """
        ollama_tools = _schema_to_ollama(tool_schemas)

        # Bounded generation options (configurable).
        try:
            from core.config import config
            temperature = float(config.get("ai.temperature", 0.3) or 0.3)
            num_predict = int(config.get("ai.max_tokens", 512) or 512)
            num_ctx = int(config.get("ai.num_ctx", 2048) or 2048)
        except Exception:
            temperature = 0.3
            num_predict = 512
            num_ctx = 2048
        gen_options = {
            "temperature": temperature,
            "num_predict": num_predict,
            "num_ctx": num_ctx,
        }

        # Build the initial message list
        o_messages: List[Dict[str, Any]] = [{"role": "system", "content": system_prompt}]
        for m in messages:
            o_messages.append({"role": m["role"], "content": m["content"]})

        # Attach any images from the vision manager (for future vision support)
        try:
            from core.vision import vision_manager
            if vision_manager.has_images:
                images = vision_manager.get_and_clear_images()
                last = o_messages[-1]
                if isinstance(last.get("content"), str):
                    last["images"] = [str(img.path) for img in images]
        except Exception:
            pass  # Vision not critical — never crash because of it

        all_tool_calls = []
        all_tool_results = []
        executed_calls = set()          # prevents duplicate tool invocations

        # Streaming is only used when there are no tools to call: with tools the
        # model may emit a text preamble *and* a tool call in the same round.
        stream_text = (
            on_token is not None
            and self.streaming_enabled
            and not ollama_tools
        )

        try:
            if stream_text:
                text = self._stream_round(o_messages, on_token, status_callback, options=gen_options)
                return AgentResponse(message=text, should_continue=True, streamed=True)
        except Exception as e:
            logger.warning("Ollama: streaming failed, falling back to non-streaming: %s", e)
            stream_text = False

        try:
            for round_num in range(self.max_tool_rounds):
                logger.info(
                    f"Ollama: Calling '{self.model}' (round {round_num + 1}/{self.max_tool_rounds})"
                )

                resp = self.client.chat(
                    model=self.model,
                    messages=o_messages,
                    tools=ollama_tools,
                    keep_alive=self.keep_alive,
                    options=gen_options,
                )

                # resp is a ChatResponse Pydantic object — use attribute access
                msg = resp.message  # ollama._types.Message

                if not msg.tool_calls:
                    # Model answered directly — return it
                    return AgentResponse(
                        message=msg.content or "",
                        should_continue=True,
                        tool_calls=all_tool_calls,
                        tool_results=all_tool_results,
                        streamed=False,
                    )

                # ---------------------------------------------------------------- #
                # Tool-call round                                                   #
                # ---------------------------------------------------------------- #
                o_messages.append(msg.model_dump())

                for tool_call in msg.tool_calls:
                    tool_name: str = tool_call.function.name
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

                    call_key = (tool_name, json.dumps(tool_args, sort_keys=True, default=str))
                    if call_key in executed_calls:
                        logger.warning(f"Ollama: duplicate tool call '{tool_name}' skipped.")
                        o_messages.append({
                            "role": "tool",
                            "content": (
                                f"The tool '{tool_name}' was already called with these exact "
                                "arguments. Its result is above. Answer the user using that "
                                "result, or call a different tool."
                            ),
                        })
                        continue

                    executed_calls.add(call_key)
                    all_tool_calls.append({"name": tool_name, "arguments": tool_args})

                    tool = tool_registry.get(tool_name)
                    if tool is None:
                        tool_result = tool_registry.execute_tool(tool_name, tool_args)
                    elif requires_confirmation(tool_name, tool.safety_level, tool_args):
                        prompt = format_confirmation_prompt(tool_name, tool_args, tool.description)
                        all_tool_results.append({
                            "status": "confirmation_needed",
                            "tool_name": tool_name,
                            "arguments": tool_args,
                            "message": prompt,
                        })
                        return AgentResponse(
                            message=prompt,
                            should_continue=True,
                            special="confirm",
                            data={"tool_name": tool_name, "params": tool_args, "confirmation_prompt": prompt},
                            tool_calls=all_tool_calls,
                            tool_results=all_tool_results,
                        )
                    else:
                        tool_result = tool_registry.execute_tool(tool_name, tool_args)

                    all_tool_results.append(tool_result.to_dict())

                    if status_callback:
                        status_callback(f"Running tool: {tool_name}...")

                    logger.info(f"Ollama: Selected tool '{tool_name}' with args {tool_args}")
                    if tool_result.status == ToolResultStatus.SUCCESS:
                        result_text = (tool_result.message or "").strip() or str(tool_result.data)
                    else:
                        result_text = f"Tool error: {tool_result.message or tool_result.error}"

                    max_result_chars = int(config.get("context.max_tool_result_chars", 1500) or 1500)
                    if len(result_text) > max_result_chars:
                        result_text = (
                            result_text[:max_result_chars]
                            + f"...[truncated, {len(result_text) - max_result_chars} chars omitted]"
                        )

                    logger.info(f"Ollama: Tool '{tool_name}' result length={len(result_text)}")
                    o_messages.append({"role": "tool", "content": result_text})

            # Exhausted tool rounds — ask for the final answer without tools.
            # This round cannot call tools, so it is safe to stream it.
            logger.warning("Ollama: tool round limit reached; requesting final answer.")
            if status_callback:
                status_callback("Finalizing answer...")

            if on_token is not None and self.streaming_enabled:
                text = self._stream_round(o_messages, on_token, status_callback, options=gen_options)
                return AgentResponse(
                    message=text, should_continue=True,
                    tool_calls=all_tool_calls, tool_results=all_tool_results, streamed=True,
                )

            resp = self.client.chat(model=self.model, messages=o_messages,
                                    keep_alive=self.keep_alive, options=gen_options)
            return AgentResponse(
                message=resp.message.content or "",
                should_continue=True,
                tool_calls=all_tool_calls,
                tool_results=all_tool_results,
            )

        except ReadTimeout as e:
            msg = (
                "Ollama timed out while generating. Try a shorter question "
                "or increase ai.request_timeout."
            )
            log_exception(e, component="OllamaProvider", stage="ollama_request",
                          context=f"model={self.model} host={self.host}")
            return AgentResponse(message=f"[AI] {msg}", should_continue=True)

        except (ConnectError, ConnectTimeout, TimeoutException) as e:
            msg = (
                f"Cannot reach the Ollama service at {self.host} "
                f"({type(e).__name__}). Start it with: ollama serve"
            )
            log_exception(e, component="OllamaProvider", stage="ollama_request",
                          context=f"model={self.model} host={self.host}")
            return AgentResponse(message=f"[AI] {msg}", should_continue=True)

        except ollama.ResponseError as e:
            status = getattr(e, "status_code", None)
            if status == 404 or "not found" in str(e).lower():
                msg = (
                    f"Model '{self.model}' is not installed. "
                    f"Run:  ollama pull {self.model}"
                )
                logger.error(msg)
                return AgentResponse(message=f"[AI] {msg}", should_continue=True)
            if "Failed to connect" in str(e):
                msg = "Cannot reach the Ollama service. Run: ollama serve"
                logger.error(msg)
                return AgentResponse(message=f"[AI] {msg}", should_continue=True)
            log_exception(e, component="OllamaProvider", stage="ollama_request",
                          context=f"status={status}")
            return AgentResponse(message=f"[AI] Ollama error: {e}", should_continue=True)

        except ollama.RequestError as e:
            msg = f"Ollama request failed: {e}. Ensure Ollama is running."
            log_exception(e, component="OllamaProvider", stage="ollama_request")
            return AgentResponse(message=f"[AI] {msg}", should_continue=True)

        except Exception as e:
            # Timeouts and anything else unexpected: log the full diagnostic
            # record (type, message, component, stage, traceback) and report
            # something the user can act on.
            log_exception(e, component="OllamaProvider", stage="ollama_request",
                          context=f"model={self.model}")
            return AgentResponse(
                message=(
                    f"[AI] The AI request failed ({type(e).__name__}: {e}). "
                    "See logs/zero.log for details."
                ),
                should_continue=True,
            )

    # ------------------------------------------------------------------ #
    # Streaming helpers                                                     #
    # ------------------------------------------------------------------ #

    def _stream_round(self, o_messages: List[Dict[str, Any]],
                      on_token: Callable[[str], None],
                      status_callback: Optional[Callable[[str], None]] = None,
                      tools: Optional[List[Dict[str, Any]]] = None,
                      options: Optional[Dict[str, Any]] = None) -> str:
        """
        Streams one model round, forwarding text chunks to ``on_token``.

        Returns the full text. Bounded by the client's read timeout, so a
        stalled server cannot hang ZERO forever.
        """
        if status_callback:
            status_callback("Generating...")

        chunks: List[str] = []
        stream = self.client.chat(
            model=self.model,
            messages=o_messages,
            tools=tools,
            stream=True,
            keep_alive=self.keep_alive,
            options=options or {},
        )
        for chunk in stream:
            piece = getattr(chunk.message, "content", "") or ""
            if piece:
                chunks.append(piece)
                on_token(piece)

        text = "".join(chunks)
        logger.info(f"Ollama: streamed {len(chunks)} chunks ({len(text)} chars).")
        return text

