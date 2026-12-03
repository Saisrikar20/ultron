# Local AI Agent (Ollama + LangChain + File Tools)

A local AI agent orchestrated with **LangChain / LangGraph** and **Ollama**, equipped with sandboxed file-calling tools.

## Hardware & Model Recommendation (8GB VRAM + 32GB RAM)

With **8GB VRAM** and **32GB System RAM**, the optimal tier for tool-calling is **7B–9B (Q4_K_M, ~4.7–6.6 GB)** so the model weights stay 100% in fast VRAM while leaving room for the KV cache (context window):

| Model | Size | Why Use It |
| --- | --- | --- |
| `hermes3:8b` *(default, already installed)* | 4.7 GB | Strong native tool calling, fits completely in 8GB VRAM |
| `llama3.1:8b` | 4.7 GB | Industry-standard tool-calling baseline for LangChain |
| `qwen3:8b` / `qwen3.5:9b` | ~5.2–6.6 GB | Top-tier structured JSON & multi-step tool execution |
| `qwen2.5-coder:14b` *(already installed)* | 9.0 GB | Heavier coding model; spills ~1–2 GB into your 32GB RAM |

> **Tip:** `agent.py` sets `num_ctx=16384` (instead of Ollama's 4096 default) so tool schemas and multi-step file operations don't get truncated.

## Setup

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

## Usage

Interactive mode:
```powershell
python agent.py
```

Single-prompt mode:
```powershell
python agent.py --prompt "Create a file hello.txt with 'Hello from local AI!' and then read it back."
```

Switch models:
```powershell
python agent.py --model llama3.1:8b
```

## Available File Tools (Sandboxed to `./workspace`)
- `list_files(directory)` — List files and folders
- `read_file(file_path)` — Read UTF-8 file contents
- `write_file(file_path, content)` — Create or overwrite a file
- `search_files(query, directory)` — Case-insensitive text search across files
- `delete_file(file_path)` — Delete a file
