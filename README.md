# Local AI Agent (Ollama + LangChain)

A privacy-first, local AI agent built with **Ollama** and **LangChain / LangGraph**. It runs on your own hardware and autonomously calls tools to manage files, check the current time, and search the web.

---

## Features

- **100% Local LLM** — Powered by Ollama with no external LLM API keys required.
- **Autonomous Tool Calling** — Uses LangGraph's ReAct loop (`create_react_agent`) to plan and chain multi-step tool calls.
- **Sandboxed File System** — All file operations are restricted to `./workspace` with path-traversal protection.
- **Time & Web Search** — Includes `get_current_time` (offline) and `web_search` (pure-Python DuckDuckGo search, no extra dependencies).
- **Hardware-Tuned** — Configured with `num_ctx=16384` for **8 GB VRAM + 32 GB RAM** systems.

---

## Architecture

```text
User Prompt
    │
    ▼
LangGraph ReAct Agent (agent.py)
    │
    ├──► ChatOllama (hermes3:8b, num_ctx=16384)
    │
    └──► Tools (tools.py)
            ├── File Tools (sandboxed to ./workspace/)
            │     ├── list_files
            │     ├── read_file
            │     ├── write_file
            │     ├── search_files
            │     └── delete_file
            └── Utility Tools
                  ├── get_current_time
                  └── web_search
```

---

## Hardware & Model Guide (8 GB VRAM + 32 GB RAM)

With **8 GB VRAM** and **32 GB System RAM**, **7B–9B (Q4_K_M)** models (~4.7–6.6 GB) are the sweet spot: weights stay in fast VRAM while leaving room for the KV cache.

| Model | Size | Notes |
| --- | --- | --- |
| `hermes3:8b` *(default)* | ~4.7 GB | Strong native tool calling; fits entirely in 8 GB VRAM |
| `llama3.1:8b` | ~4.7 GB | Standard tool-calling baseline for LangChain |
| `qwen3:8b` / `qwen3.5:9b` | ~5.2–6.6 GB | High-accuracy structured JSON and multi-step tool execution |
| `qwen2.5-coder:14b` | ~9.0 GB | Larger coding model; spills ~1–2 GB into 32 GB system RAM |

---

## Prerequisites

- **Python 3.10+**
- **Ollama** installed and running ([ollama.com](https://ollama.com))
- A tool-calling model pulled locally:
  ```powershell
  ollama pull hermes3:8b
  ```

---

## Setup

```powershell
git clone https://github.com/Saisrikar20/AI-Agent-local.git
cd AI-Agent-local

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## Usage

### Interactive Chat
```powershell
python agent.py
```

### Single Prompt
```powershell
python agent.py --prompt "Create notes.txt with 'Hello World' and read it back."
```

### CLI Options
| Flag | Default | Description |
| --- | --- | --- |
| `--model` | `hermes3:8b` | Ollama model name (or set `OLLAMA_MODEL` env var) |
| `--num-ctx` | `16384` | Context window size in tokens |
| `--prompt` | `None` | Run a single prompt and exit |

Example with another model:
```powershell
python agent.py --model llama3.1:8b --num-ctx 32768
```

---

## Available Tools

### File Tools (Sandboxed to `./workspace`)
| Tool | Description |
| --- | --- |
| `list_files(directory=".")` | Lists files and subdirectories |
| `read_file(file_path)` | Reads UTF-8 text contents of a file |
| `write_file(file_path, content)` | Creates or overwrites a file |
| `search_files(query, directory=".")` | Case-insensitive text search across files |
| `delete_file(file_path)` | Deletes a file from the workspace |

### Utility Tools
| Tool | Description |
| --- | --- |
| `get_current_time()` | Returns the current local date and time |
| `web_search(query, max_results=5)` | Searches the web via DuckDuckGo |

---

## Project Structure

```text
.
├── agent.py            # LangGraph ReAct agent & CLI entrypoint
├── tools.py            # Sandboxed file, time, and web search tools
├── requirements.txt    # Python dependencies
├── .gitignore          # Excludes .venv/, __pycache__/, and workspace/
└── README.md           # Project documentation
```
