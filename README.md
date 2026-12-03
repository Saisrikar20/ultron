# Local AI Agent (Ollama + LangChain)

A privacy-first, 100% offline AI agent built with **Ollama** and **LangChain / LangGraph**, equipped with sandboxed file-system tools for autonomous file creation, reading, searching, and management.

---

## Features

- **Fully Local & Private** — Runs entirely on your machine via Ollama; no external API keys or cloud calls required.
- **Autonomous Tool Calling** — Uses LangGraph's ReAct agent loop (`create_react_agent`) to plan multi-step file operations.
- **Sandboxed Workspace** — All file operations are strictly confined to `./workspace` with path-traversal protection.
- **Hardware-Tuned Defaults** — Configured with `num_ctx=16384` to prevent tool-schema truncation on **8 GB VRAM + 32 GB RAM** systems.
- **Flexible CLI** — Supports both interactive chat mode and single-prompt execution, with runtime model switching.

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
    └──► Sandboxed File Tools (tools.py) ──► ./workspace/
            ├── list_files
            ├── read_file
            ├── write_file
            ├── search_files
            └── delete_file
```

---

## Hardware & Model Recommendations (8 GB VRAM + 32 GB RAM)

For an **8 GB VRAM / 32 GB System RAM** setup, **7B–9B (Q4_K_M)** models (~4.7–6.6 GB) are ideal: model weights stay 100% in fast VRAM while leaving headroom for the KV cache.

| Model | Size | Notes |
| --- | --- | --- |
| `hermes3:8b` *(default)* | ~4.7 GB | Strong native tool calling; fits entirely in 8 GB VRAM |
| `llama3.1:8b` | ~4.7 GB | Industry-standard tool-calling baseline for LangChain |
| `qwen3:8b` / `qwen3.5:9b` | ~5.2–6.6 GB | High-accuracy structured JSON & multi-step tool execution |
| `qwen2.5-coder:14b` | ~9.0 GB | Heavier coding model; spills ~1–2 GB into 32 GB system RAM |

---

## Prerequisites

- **Python 3.10+**
- **Ollama** installed and running ([ollama.com](https://ollama.com))
- At least one tool-calling model pulled, e.g.:
  ```powershell
  ollama pull hermes3:8b
  ```

---

## Installation

```powershell
git clone https://github.com/Saisrikar20/AI-Agent-local.git
cd AI-Agent-local

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

---

## Usage

### Interactive Mode
```powershell
python agent.py
```

### Single-Prompt Mode
```powershell
python agent.py --prompt "Create a file named notes.txt with 'Hello World' and read it back."
```

### CLI Options
| Flag | Default | Description |
| --- | --- | --- |
| `--model` | `hermes3:8b` | Ollama model name (or set `OLLAMA_MODEL` env var) |
| `--num-ctx` | `16384` | Context window size in tokens |
| `--prompt` | `None` | Run a single prompt and exit |

Example with a different model:
```powershell
python agent.py --model llama3.1:8b --num-ctx 32768
```

---

## Available File Tools

All tools operate exclusively inside `./workspace`:

| Tool | Description |
| --- | --- |
| `list_files(directory=".")` | Lists files and subdirectories |
| `read_file(file_path)` | Reads UTF-8 text contents of a file |
| `write_file(file_path, content)` | Creates or overwrites a file |
| `search_files(query, directory=".")` | Case-insensitive text search across files |
| `delete_file(file_path)` | Deletes a file from the workspace |

---

## Project Structure

```text
.
├── agent.py            # LangGraph ReAct agent & CLI entrypoint
├── tools.py            # Sandboxed file-calling tools
├── requirements.txt    # Python dependencies
├── .gitignore          # Excludes .venv, __pycache__, and workspace/
└── README.md           # Project documentation
```
