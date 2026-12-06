# Ultron OS — Local AI Agent, Voice Suite & Cockpit HUD

A privacy-first, local Windows AI assistant built with **Ollama** and **LangChain / LangGraph**, featuring a Jarvis-inspired web cockpit HUD, offline **WSL2 Mirage** screen vision & **Cactus Whistle** speech-to-text, the official **Handy** (`cjpais/Handy`) web UI + floating Python pill, and the official **VoiceStudio** (`debpalash/VoiceStudio`) web UI for neural speech output.

---

## Highlights

- **100% Local Reasoning & Memory** — Powered by Ollama (`hermes3:8b` default, `num_ctx=16384`) with persistent SQLite conversation checkpoints (`ultron_memory.db`) and local workspace/Obsidian RAG (`ultron_rag.db`).
- **34 Autonomous Tools** — File management (sandboxed to `./workspace`), app launching, GUI automation, Playwright website navigation, WSL2 Mirage screen vision, RAG indexing/search, and VoiceStudio integration.
- **Voice-to-Prompt via Handy + Floating Pill** — Captures speech from Windows `winmm.dll`, transcribes offline via WSL2 Whistle (`127.0.0.1:8766`), pops up a floating `tkinter` status pill (`handy_pill.py`), and includes a TTS mute guard + self-echo filter so Ultron ignores its own speaker output.
- **Hot-Plug Headset Microphone Priority** — Dynamically re-enumerates `winmm.dll` `waveIn` capture devices on every recording, automatically prioritizing plugged-in headset / USB / Bluetooth mics over built-in laptop arrays and virtual loopback devices.
- **Professional Voice Output via VoiceStudio** — Routes Ultron replies through VoiceStudio (`http://127.0.0.1:3900/v1/audio/speech`), auto-starting `voicestudio_web.py` on demand with direct `edge-tts` fallback.
- **Standalone Official Web UIs (No Blocked `.exe` Downloads)** — Serves locally built React frontends from the cloned `handy/` (`:8769`) and `voicestudio/` (`:3900`) repositories directly in your default browser.
- **Controller Auto-Launch & Steam Recovery** — `controller_watcher.py` monitors XInput (`XInput1_4.dll`) and `winmm` game controllers in the background and launches Steam when a controller connects, including automatic recovery if Steam is minimized headless in the system tray.

---

## Quick Launchers (Default Browser)

Double-click any `.bat` file in `g:\ai agent\` to start the service and open it in your Windows **default browser**:

| Launcher | Port / UI | What It Starts |
| --- | --- | --- |
| `launch_ultron.bat` | `http://127.0.0.1:8768` | Ultron OS Cockpit HUD (also auto-starts Handy `:8769` and VoiceStudio `:3900` if offline) |
| `launch_handy.bat` | `http://127.0.0.1:8769` | Official `cjpais/Handy` React UI backed by Windows mic + WSL2 Whistle |
| `launch_handy_pill.bat` | Desktop overlay | Standalone floating Python (`tkinter`) Handy dictation pill |
| `launch_voicestudio.bat` | `http://127.0.0.1:3900` | Official `debpalash/VoiceStudio` React UI + local OpenAI-compatible speech API |

Or run from a terminal inside the virtual environment:

```powershell
# Ultron OS HUD (default port 8765, or pass --port 8768)
.\.venv\Scripts\python.exe agent.py --web

# Interactive CLI chat / single prompt
.\.venv\Scripts\python.exe agent.py
.\.venv\Scripts\python.exe agent.py --prompt "List files in workspace and check system info."

# Voice CLI loop
.\.venv\Scripts\python.exe agent.py --voice

# Standalone web apps
.\.venv\Scripts\python.exe handy_web.py --port 8769
.\.venv\Scripts\python.exe voicestudio_web.py --port 3900
.\.venv\Scripts\pythonw.exe handy_pill.py
```

---

## Architecture

```text
Default Browser (Ultron OS HUD :8768 / :8765)
    ├──► LangGraph ReAct Agent (agent.py) + ChatOllama (hermes3:8b)
    │       ├──► Persistent Checkpoints (ultron_memory.db)
    │       └──► 34 Tools (tools.py, mirage_wrapper.py, rag.py, web_navigator.py, voicestudio_bridge.py)
    ├──► Voice I/O (voice.py + handy_pill.py + WSL2 Whistle :8766)
    │       ├──► Auto Headset Mic Selection (winmm.dll waveIn)
    │       ├──► Global Hotkeys: Ctrl+Alt+Space (Command), Ctrl+Alt+D (Dictate Anywhere)
    │       └──► TTS Echo Guard (/api/voice/speaking + self-echo filter)
    ├──► Controller Watcher (controller_watcher.py -> XInput + winmm -> Steam)
    └──► Local Companion Apps
            ├──► Handy Web UI (handy_web.py -> handy/dist on :8769)
            ├──► VoiceStudio Web UI (voicestudio_web.py -> voicestudio/frontend/dist on :3900)
            └──► WSL2 Mirage Vision + Whistle Server (wsl_mirage_server.py on :8766)
```

---

## Setup

### Prerequisites
- **Windows 10/11** with **Python 3.10+** (tested on Python 3.14 `.venv`)
- **Ollama** running locally ([ollama.com](https://ollama.com)) with a tool-calling model:
  ```powershell
  ollama pull hermes3:8b
  ```
- **WSL2** (for `wsl_mirage_server.py` screen vision & local Cactus Whistle speech transcription)
- **Node.js** (only needed if rebuilding `handy/dist` or `voicestudio/frontend/dist` from source)

### Install Python Environment

```powershell
git clone https://github.com/Saisrikar20/AI-Agent-local.git
cd AI-Agent-local

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
playwright install chromium
```

### Rebuilding the Bundled Official Frontends (Optional)
- **Handy (`handy/dist`)**:
  ```powershell
  cd handy
  npm install --ignore-scripts
  npm install --no-save --ignore-scripts rollup@npm:@rollup/wasm-node
  npx vite build
  ```
- **VoiceStudio (`voicestudio/frontend/dist`)**:
  ```powershell
  cd voicestudio\electron
  npm install --ignore-scripts
  npx vite build --config vite.web.config.ts
  ```

---

## CLI Options (`agent.py`)

| Flag | Default | Description |
| --- | --- | --- |
| `--model` | `hermes3:8b` | Ollama model name (or `OLLAMA_MODEL` env var) |
| `--num-ctx` | `16384` | Context window size in tokens |
| `--thread` | `default` | SQLite conversation memory thread ID |
| `--web` | `False` | Launch Ultron OS HUD web server |
| `--port` | `8765` | Port for `--web` mode (`launch_ultron.bat` uses `8768`) |
| `--no-browser` | `False` | Do not auto-open browser in `--web` mode |
| `--voice` | `False` | Terminal push-to-talk voice mode |
| `--prompt` | `None` | Execute a single prompt and exit |

---

## Hardware & Model Guide (8 GB VRAM + 32 GB RAM)

| Model | Size | Notes |
| --- | --- | --- |
| `hermes3:8b` *(default)* | ~4.7 GB | Strong native tool calling; fits inside 8 GB VRAM |
| `llama3.1:8b` | ~4.7 GB | Reliable LangChain tool-calling baseline |
| `qwen3:8b` / `qwen3.5:9b` | ~5.2–6.6 GB | Strong structured JSON and multi-step tool execution |
| `qwen2.5-coder:14b` | ~9.0 GB | Larger coding model (spills ~1–2 GB into system RAM) |

---

## Available Tools (34 Total)

### File, System, App & GUI Tools (`tools.py` — 21 tools)
| Tool | Description |
| --- | --- |
| `list_files`, `read_file`, `write_file`, `search_files`, `delete_file` | UTF-8 file operations sandboxed to `./workspace` |
| `get_current_time` | Returns local date and time |
| `web_search` | Searches the web via DuckDuckGo |
| `list_apps` | Lists installed Windows Start Menu / Store apps (`Get-StartApps`) |
| `ultron` | Launches installed apps, EXEs, or URIs (with Steam tray/login recovery) |
| `capture_screen` | Saves a Windows screen capture inside `./workspace` |
| `get_clipboard`, `set_clipboard` | Reads and writes the Windows clipboard |
| `run_command`, `get_system_info` | Runs shell commands and reports Windows system stats |
| `click_at`, `type_text`, `press_hotkey`, `scroll_screen` | Mouse and keyboard automation |
| `mirage_find_element`, `mirage_click_target` | Finds and clicks on-screen UI elements using Mirage OCR/vision |
| `dictate_anywhere` | Dictates offline via Handy + pastes into the active window |

### Vision (`mirage_wrapper.py` — 2 tools)
| Tool | Description |
| --- | --- |
| `mirage_describe_image` | Describes screenshots/images via the WSL2 Mirage backend (`:8766`) |
| `mirage_extract_from_image` | Extracts structured text / OCR from images via Mirage |

### Knowledge & RAG (`rag.py` — 3 tools)
| Tool | Description |
| --- | --- |
| `rag_index_folder` | Indexes `./workspace` or an Obsidian vault into `ultron_rag.db` |
| `rag_search` | Semantic search over indexed local notes and files |
| `rag_stats` | Reports indexed document and chunk counts |

### Website Navigation (`web_navigator.py` — 6 tools)
| Tool | Description |
| --- | --- |
| `web_open`, `web_inspect`, `web_click`, `web_type`, `web_scroll`, `web_close` | Interactive browser automation via Playwright |

### VoiceStudio (`voicestudio_bridge.py` — 2 tools)
| Tool | Description |
| --- | --- |
| `voicestudio_status` | Checks or reports status of the local VoiceStudio server (`127.0.0.1:3900`) |
| `voicestudio_list_voices` | Lists available VoiceStudio voices |

---

## Project Structure

```text
.
├── agent.py                 # LangGraph ReAct agent, fast app matcher & CLI entrypoint
├── web_ui.py                # Ultron OS Jarvis HUD server, voice loop & API routes
├── tools.py                 # 21 local file, app/Steam launcher, system, clipboard & GUI tools
├── voice.py                 # Hot-plug winmm headset mic capture, hotkeys & WSL2 Whistle STT
├── controller_watcher.py    # Background XInput + winmm game controller -> Steam launcher
├── handy_web.py             # Standalone Handy React UI server (:8769) + Tauri API shim
├── handy_pill.py            # Floating Python (tkinter) dictation pill overlay
├── voicestudio_web.py       # Standalone VoiceStudio React UI & speech server (:3900)
├── voicestudio_bridge.py    # VoiceStudio client, auto-launcher & LangChain tools
├── mirage_wrapper.py        # WSL2 Mirage & Whistle client and vision tools
├── wsl_mirage_server.py     # WSL2 FastAPI/HTTP vision & Whistle transcription server (:8766)
├── rag.py                   # Local workspace & Obsidian SQLite RAG engine
├── web_navigator.py         # Playwright interactive web navigation tools
├── launch_ultron.bat        # Opens Ultron OS HUD (:8768) in default browser
├── launch_handy.bat         # Opens Handy Web UI (:8769) in default browser
├── launch_handy_pill.bat    # Starts standalone floating Handy pill
├── launch_voicestudio.bat   # Opens VoiceStudio Web UI (:3900) in default browser
├── requirements.txt         # Python dependencies
├── handy/                   # Cloned cjpais/Handy repo + built dist/ frontend
├── voicestudio/             # Cloned debpalash/VoiceStudio repo + built frontend/dist/
└── .gitignore               # Excludes .venv/, workspace/, handy/, voicestudio/, and local DBs
```
