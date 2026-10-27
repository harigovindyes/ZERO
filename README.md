# ZERO Assistant v0.7.1

A Windows AI assistant with a futuristic JARVIS-aesthetic desktop GUI and a full terminal fallback.

## Features

### Desktop GUI (v0.7.1)
- **JARVIS-aesthetic interface** — deep navy/black background, electric cyan accents, animated ZERO core
- **Animated AI core** — reflects real application state (idle, thinking, responding, tool execution, offline)
- **Streaming chat** — tokens appear progressively as the model generates; completed responses remain visible
- **System status panel** — live CPU, RAM, battery, network, and Ollama status
- **Navigation** — Chat · System Status · Settings · About
- **Non-blocking UI** — all Ollama/agent calls run on a background thread
- **Ctrl+Space** — brings the desktop window to focus (same as terminal)

### Terminal / CLI (original, preserved)
- All original commands remain fully functional
- Smart Search, `find`, `open`, `info`
- Tool calling and multi-step execution
- Conversation context and memory
- Safety confirmations for destructive operations
- Ollama + `qwen2.5:1.5b` streaming

## Requirements

```
keyboard==0.13.5
pyttsx3
SpeechRecognition
PyAudio
httpx
ollama
psutil         # new in v0.7 — system monitoring
```

Install with:
```bash
pip install -r requirements.txt
```

## How to Run

### Desktop GUI (recommended)
```bash
python gui_main.py
```

### Terminal / CLI (developer fallback)
```bash
python main.py
```

Both share the same AI engine, tools, config, and conversation context.

## Configuration

Config is stored in `%APPDATA%\ZERO\config.json` (created on first run).

Key settings:
| Key | Default | Description |
|-----|---------|-------------|
| `ai.provider` | `"none"` | Set to `"ollama"` to enable AI |
| `ai.model` | `""` | e.g. `"qwen2.5:1.5b"` |
| `ai.ollama_host` | `"http://127.0.0.1:11434"` | Ollama service URL |
| `ai.max_tokens` | `512` | Max response length |
| `ai.num_ctx` | `2048` | Context window (keep small for RAM) |
| `ai.stream` | `true` | Token streaming |

Example config for Ollama:
```json
{
  "ai": {
    "provider": "ollama",
    "model": "qwen2.5:1.5b",
    "ollama_host": "http://127.0.0.1:11434"
  }
}
```

## Architecture

```
gui_main.py          ← Desktop GUI entry point
main.py              ← Terminal REPL entry point

gui/
  app.py             ← Main Tk window (ZeroApp, ChatPane, AnimatedCore, ...)
  agent_bridge.py    ← Thread-safe adapter between GUI and core.agent
  system_monitor.py  ← Background psutil poller

core/
  agent.py           ← Central orchestrator (shared by GUI + terminal)
  llm.py             ← LLM provider interface
  providers/
    ollama_provider.py  ← Ollama integration (streaming, tool calling)
  config.py          ← Configuration
  context.py         ← Conversation history + long-term memory
  safety.py          ← Destructive action confirmations
  tools.py           ← Tool registry
  perf.py            ← Performance tracing

tools/
  file_tools.py      ← find, open, info, create, move, copy, delete, ...
  system_tools.py    ← cpu, ram, battery, volume, screenshot, network, ...
  registration.py    ← Registers all tools
```

## Tests

```bash
# GUI regression tests (20 tests — does not require Ollama)
python test_gui.py

# Core AI unit tests
python test_core_ai.py

# Ollama provider unit tests
python test_ollama_provider.py

# End-to-end Ollama tests (requires running Ollama)
python test_e2e_ollama.py

# All file type tests
python test_filetypes.py
```

## Performance (v0.6.2 measurements on i3 12th Gen, 8 GB RAM, Intel UHD)

- `hello` → ~0.55s end-to-end, TTFT ~0.10s (streamed)
- `how are you?` → ~1.4s end-to-end, TTFT ~0.09s
- System/battery/disk query → ~4s including one tool round
- General conversation uses 0 tool schemas (pure conversation path)

The GUI adds no measurable latency over the terminal — Ollama calls are identical.

## v0.7.1 Changes

- **FIX**: Resolved chat composer getting stuck after first message submission.
- **FIX**: Replaced raw text placeholder with overlay label preventing message input collisions and persistent placeholder flags.
- **FIX**: Eliminated worker-thread cross-thread blocking and `RuntimeError: main thread is not in main loop` exceptions on Windows Python 3.13.
- **FIX**: Added task-ID tracking and thread-safe queue dispatching in `AgentBridge` preventing race conditions during rapid submissions.
- **FIX**: Centralized UI state restoration into `_reset_to_idle()` with robust `finally` guarantees on all completion and error paths.
- **NEW**: 10 comprehensive regression tests in `test_gui.py` verifying multi-message flows, keyboard/button recovery, exceptions, provider failures, duplicate submission blocking, and streaming restoration.

## v0.7.0 Changes

- **NEW**: Desktop GUI (`gui_main.py`, `gui/app.py`)
- **NEW**: `AgentBridge` — clean thread-safe adapter for GUI submissions
- **NEW**: `SystemMonitor` — live system metrics via psutil
- **NEW**: `test_gui.py` — regression test suite
- **NEW**: `psutil` dependency for system monitoring
- **UNCHANGED**: All terminal/CLI functionality, agent, Ollama, tools, safety, context, streaming

## Known Limitations (v0.7.1)

- Voice input/output (Ctrl+V / TTS) is available in the agent but not surfaced in the GUI yet
- System tray integration is not implemented
- Safety confirmation dialogs appear as text messages in chat (full dialog box in next release)
- Vision (image input) is not implemented in the GUI
- Long conversations (50+ turns) may cause the chat pane to scroll slowly on older machines
