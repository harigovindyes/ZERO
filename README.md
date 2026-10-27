# ZERO Assistant v0.4.2a

A terminal-based desktop assistant.

## Features
- Modular command structure
- Built-in logging
- Windows compatible

## How to Run
Ensure you have Python installed, then run:

```bash
python main.py
```
Or depending on your setup:
```bash
py main.py
```

## Performance (v0.6.2 optimization pass)

Measured on Intel Core i3 12th Gen, 8 GB RAM, Intel UHD, Windows, Ollama qwen2.5:1.5b.

- `hello`: ~0.55s end-to-end, TTFT ~0.10s (streamed)
- `how are you?`: ~1.4s end-to-end, TTFT ~0.09s (streamed)
- General conversation uses 0 tool schemas (pure conversation)
- System/battery/disk query: ~4s end-to-end including one tool round

Bottlenecks found and fixed:
- Conversation history sent unbounded (up to 50 turns) -> bounded to context.max_turns (6)
- Memory facts sent in full -> bounded to context.max_memory_facts (5)
- Tool heuristic used non-existent tool names and fell back to sending all 34 schemas -> corrected names; no-match now sends 0 tools
- num_predict/num_ctx mismatch caused model reloads -> preload now uses the same options as requests
- ConnectTimeout was not handled gracefully -> now handled
- Message contents were not truncated -> truncated to context.max_message_chars

Configuration keys added: ai.num_ctx (default 2048), context.max_memory_facts (default 5). Defaults changed: ai.max_tokens 2048->512, ai.max_tool_rounds 4->3, context.max_prompt_chars 12000->6000.
