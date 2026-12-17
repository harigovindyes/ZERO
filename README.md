# ZERO Assistant v0.9 "Neon Void"

A Windows AI assistant with a **Neon Void** animated desktop GUI and a full colourised terminal fallback.

## Features

### Desktop GUI (v0.9 — Neon Void)
- **Neon Void interface** — glassmorphism panels, deep-space void background, and cyan / magenta / amber neon accents
- **Animated holographic core** — the ZERO sphere orbits with particle rings, pulse halos, and state-reactive colours (idle / thinking / responding / tools / offline)
- **Quick-start actions** — jump into file search, web research, or live system telemetry from the landing screen
- **Readable conversations** — a centred message column keeps long answers comfortable on wide displays
- **Two deliberate screens** — a ZERO landing dashboard and a readable conversation view
- **Streaming chat with typewriter reveal** — tokens appear progressively with smooth bubble entrance animations
- **System status** — compact live CPU, RAM, and battery meters plus clear Ollama connection state in the nav bar and System view
- **Navigation** — New Chat · Chat · History · System · Settings · About
- **Non-blocking UI** — all Ollama/agent calls run on a background thread
- **Ctrl+Space** — brings the desktop window to focus (same as terminal)
- **Ctrl+K** — command palette for quick actions (new chat, history, system, settings, clear, voice)
- **Conversation history** — recent turns are retained in a bounded local JSON history
- **Message actions** — copy responses and open disclosed source links in the system browser
- **Voice toggle** — press the mic button in the composer to toggle voice input
- **Collapsible sidebar** — click the ≡ icon to collapse the nav to a narrow rail
- **Dark title bar** — native Windows dark-mode caption with custom window controls
- **Toast notifications** — non-blocking slide-in alerts at top-right
- **Reduced motion** — respects Windows "Show animations" setting and `ui.reduce_motion` config

### Internet Access (Phase 1 — v0.8.0)
- **`web_search`** — real web search via Tavily API (TAVILY_API_KEY required) with DuckDuckGo HTML fallback
- **`read_webpage`** — public URL fetching, HTML text extraction, SSRF protection, redirect validation
- **`get_weather`** — live weather from Open-Meteo (no API key required), current conditions + forecast

### Terminal / CLI (original, preserved, now colourised)
- All original commands remain fully functional
- Smart Search, `find`, `open`, `info`
- Tool calling and multi-step execution
- Conversation context and memory
- Safety confirmations for destructive operations
- Ollama + `qwen2.5:1.5b` streaming
- **ANSI colour output** — success/warning/error/info indicators, spinners, progress bars, and boxed layouts
- **Smooth spinner** — braille-animated thinking indicator with status messages

## Requirements

```
keyboard==0.13.5
pyttsx3
SpeechRecognition
PyAudio
httpx
ollama
psutil         # system monitoring
tavily-python  # web search (optional — DDG fallback if key not set)
```

Install with:
```bash
pip install -r requirements.txt
```

## Internet Access Setup

### Web Search (Tavily API — Recommended)

Tavily provides real, reliable search results. DuckDuckGo HTML scraping is used as a fallback but may be blocked by anti-bot measures.

1. Get a free API key at [https://tavily.com](https://tavily.com)
2. Set the environment variable **before** starting ZERO:

**PowerShell (session):**
```powershell
$env:TAVILY_API_KEY = "tvly-your-key-here"
python gui_main.py
```

**Persistent (System Environment Variables → Edit → New):**
```
Variable: TAVILY_API_KEY
Value:    tvly-your-key-here
```

> **Security**: Never hardcode the key in source files. ZERO reads it from the environment only.

ZERO will automatically use Tavily when the key is present and fall back to DuckDuckGo when it is not.

### Weather (Open-Meteo — No Key Required)

Weather uses [Open-Meteo](https://open-meteo.com) — free, documented, no registration.

**Optional default city** (saves asking every time):
In `%LOCALAPPDATA%\ZERO\config.json`:
```json
{
  "weather": {
    "default_location": "Kochi"
  }
}
```

### Webpage Reading

No configuration required. ZERO fetches public URLs, extracts readable text, and enforces SSRF protection automatically.

## How to Run

### Desktop GUI (recommended — Neon Void)
```bash
python gui_main.py
```

### Terminal / CLI (developer fallback)
```bash
python main.py
```

Both share the same AI engine, tools, config, and conversation context.

### Refreshing the Windows app

After changing the source, run this from PowerShell in the project folder:

```powershell
.\build_zero.ps1
```

This rebuilds the packaged app, updates the installed copy in
`%LOCALAPPDATA%\Programs\ZERO`, and repoints the ZERO Desktop and Start Menu
shortcuts to that copy. Close ZERO before rebuilding. The `.exe` is a compiled
snapshot; source edits do not change it until this build command is run.

To create a setup executable for distribution, use `.\build_installer.ps1`
after installing Inno Setup 6.

## Configuration

Config is stored in `%LOCALAPPDATA%\ZERO\config.json` (created on first run).

Key settings:
| Key | Default | Description |
|-----|---------|-------------|
| `ai.provider` | `"none"` | Set to `"ollama"` to enable AI |
| `ai.model` | `""` | e.g. `"qwen2.5:1.5b"` |
| `ai.ollama_host` | `"http://127.0.0.1:11434"` | Ollama service URL |
| `ai.max_tokens` | `512` | Max response length |
| `ai.num_ctx` | `2048` | Context window (keep small for RAM) |
| `ai.stream` | `true` | Token streaming |
| `weather.default_location` | `""` | Default city for weather queries |
| `ui.reduce_motion` | `false` | Reduce motion for accessibility; Windows animation settings are also respected |

Example config for Ollama:
```json
{
  "ai": {
    "provider": "ollama",
    "model": "qwen2.5:1.5b",
    "ollama_host": "http://127.0.0.1:11434"
  },
  "weather": {
    "default_location": "Kochi"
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
assets/zero-core*.png ← Bundled sphere artwork

core/
  agent.py           ← Central orchestrator (shared by GUI + terminal)
  llm.py             ← LLM provider interface + heuristic tool selection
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
  web_search.py      ← web_search (Tavily + DDG fallback)
  web_reader.py      ← read_webpage (HTML extraction, SSRF protection)
  weather_tool.py    ← get_weather (Open-Meteo, no key required)
  web_utils.py       ← Shared: URL validation, SSRF, HTTP client factory
  registration.py    ← Registers all tools
```

## Tests

```bash
# All tests (187 total, no network required)
python -m pytest -v

# Web tool tests only
python -m pytest test_web_search.py test_web_reader.py test_weather_tool.py test_web_utils.py test_tool_registration.py -v

# GUI regression tests (does not require a running Ollama instance)
python test_gui.py

# Core AI unit tests
python test_core_ai.py

# Ollama provider unit tests
python test_ollama_provider.py

# End-to-end Ollama tests (requires running Ollama)
python test_e2e_ollama.py
```

## Security

ZERO implements multiple layers of protection for internet access:

| Protection | Implementation |
|------------|---------------|
| URL scheme validation | Only `http`/`https` allowed; `file`, `javascript`, `data` etc. blocked |
| SSRF protection | Private, loopback, link-local, multicast IPs rejected |
| DNS validation | Hostnames resolved; private-resolving hosts rejected |
| Redirect validation | Each redirect hop individually validated |
| Response size limit | 2 MB hard cap; streaming read with early abort |
| Timeout enforcement | 15-second connect+read timeout on all requests |
| Secret protection | API key read from environment only; never logged or persisted |
| Content isolation | Webpage content treated as untrusted; scripts never executed |
| No command execution | No eval, exec, or subprocess from web content |

## Performance (v0.6.2 measurements on i3 12th Gen, 8 GB RAM, Intel UHD)

- `hello` → ~0.55s end-to-end, TTFT ~0.10s (streamed)
- `how are you?` → ~1.4s end-to-end, TTFT ~0.09s
- System/battery/disk query → ~4s including one tool round
- General conversation uses 0 tool schemas (pure conversation path)

## v0.8.0 Changes (Phase 1: Internet Access)

- **NEW**: `tools/web_search.py` — `web_search` tool with Tavily API (primary) + DuckDuckGo HTML (fallback)
- **NEW**: `tools/web_reader.py` — `read_webpage` tool: HTML fetch, text extraction, SSRF protection
- **NEW**: `tools/weather_tool.py` — `get_weather` tool: live weather via Open-Meteo (no API key)
- **NEW**: `tools/web_utils.py` — shared URL validation, SSRF protection, HTTP client factory
- **FIX**: `tools/web_utils.py` — corrected `httpx.Timeout` constructor call (all 4 params required)
- **FIX**: `tools/weather_tool.py` — removed `is_rain` from Open-Meteo `current` variables (not a valid field)
- **NEW**: `tools/registration.py` — registers `WeatherTool`, `WebReaderTool`, `WebSearchTool`
- **NEW**: `core/llm.py` — heuristic keyword mapping for `web_search`, `read_webpage`, `get_weather`
- **NEW**: `tavily-python` added to `requirements.txt`
- **NEW**: 25 web search tests, 25 web reader tests, 51 weather tests, 21 web_utils tests, 10 tool registration tests
- **UNCHANGED**: All GUI, terminal, file/system tools, Ollama integration

## v0.8.3 Changes (Web Research Answers)

- **Answer-first research** — grounded answers no longer include raw URL lists or numbered source appendices by default.
- **Verified source disclosure** — source titles, domains, URLs, publication dates, and retrieved evidence stay structured and persist with conversation history.
- **Explicit citations** — asking for sources expands them in the GUI or prints a text source list in the CLI; no disclosure appears when search returned no verified sources.
- **Streaming limitation** — grounded web answers remain non-streaming so internal prompts, tool output, and source metadata cannot leak into user-facing tokens.

## Known Limitations (v0.8.3)

- **Tavily API key required for reliable web search** — DuckDuckGo HTML is blocked by anti-bot measures. Get a free key at https://tavily.com
- Voice input/output (Ctrl+V / TTS) is available in the agent but not surfaced in the GUI yet
- System tray integration is not implemented
- Safety confirmation dialogs appear as text messages in chat (full dialog box in next release)
- Vision (image input) is not implemented in the GUI
- Long conversations (50+ turns) may cause the chat pane to scroll slowly on older machines
