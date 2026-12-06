"""Ultron Local AI Agent with Ollama, LangChain/LangGraph, WSL Mirage vision, and Cockpit HUD."""

import argparse
import os
import sqlite3
from pathlib import Path
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent
from mirage_wrapper import MIRAGE_TOOLS, ensure_wsl_mirage_server
from rag import RAG_TOOLS
from tools import FILE_TOOLS, WORKSPACE_DIR
from voicestudio_bridge import VOICESTUDIO_TOOLS
from web_navigator import WEB_NAV_TOOLS

try:
    from langgraph.checkpoint.sqlite import SqliteSaver
except ImportError:
    SqliteSaver = None

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "hermes3:8b")
MEMORY_DB_PATH = Path(__file__).resolve().parent / "ultron_memory.db"
ALL_TOOLS = [*FILE_TOOLS, *MIRAGE_TOOLS, *RAG_TOOLS, *WEB_NAV_TOOLS, *VOICESTUDIO_TOOLS]

SYSTEM_PROMPT = (
    "You are Ultron, a sharp, capable local AI assistant running on Windows with a WSL2 Mirage vision backend.\n"
    f"All file operations are sandboxed to: {WORKSPACE_DIR}\n"
    "Available tools:\n"
    "- Files: list_files, read_file, write_file, search_files, delete_file\n"
    "- RAG / Knowledge: rag_search, rag_index_folder, rag_stats (semantic search over workspace/Obsidian notes)\n"
    "- Website Navigation (Playwright + Edge): web_open, web_inspect, web_click, web_type, web_scroll, web_close\n"
    "- Vision (WSL Mirage + VLM): capture_screen, mirage_describe_image, mirage_extract_from_image, mirage_find_element, mirage_click_target\n"
    "- GUI Navigation: click_at, type_text, press_hotkey, scroll_screen\n"
    "- Desktop & System: ultron (launch any installed app/URL), list_apps (discover installed apps), get_clipboard, set_clipboard, run_command, get_system_info, get_current_time\n"
    "- Web: web_search\n"
    "RULES:\n"
    "1. Whenever the user asks to open, launch, or start an app/program/software (e.g. 'Open Steam', 'Launch Chrome'), ALWAYS call the `ultron` tool with the clean app name (ignore trailing speech noise). NEVER instruct the user to open icons manually.\n"
    "2. When asked to scan or describe the screen, call `capture_screen` then `mirage_describe_image`.\n"
    "3. Always use tools to verify real state instead of guessing."
)


def _get_checkpointer():
    """Return a persistent SQLite checkpointer if available, else in-memory."""
    if SqliteSaver is not None:
        conn = sqlite3.connect(str(MEMORY_DB_PATH), check_same_thread=False)
        saver = SqliteSaver(conn)
        if hasattr(saver, "setup"):
            saver.setup()
        return saver
    return MemorySaver()


def build_agent(model_name: str = DEFAULT_MODEL, num_ctx: int = 16384):
    """Initialize ChatOllama tuned for 8GB VRAM + 32GB RAM and bind all tools."""
    llm = ChatOllama(
        model=model_name,
        temperature=0.1,
        num_ctx=num_ctx,
    )
    return create_react_agent(
        llm,
        tools=ALL_TOOLS,
        prompt=SYSTEM_PROMPT,
        checkpointer=_get_checkpointer(),
    )


def maybe_fast_app_launch(prompt: str) -> str | None:
    """Deterministically handle direct 'open/launch/start <app or url>' commands."""
    import re
    import shutil
    from tools import APP_ALIASES, list_installed_apps, ultron
    from web_navigator import web_open

    clean_prompt = re.sub(
        r"^\s*(?:(?:hey|hi|ok)\s+)?(?:ultron|jarvis|tran|ultra)[,:\s]+",
        "",
        prompt.strip(),
        flags=re.IGNORECASE,
    )
    clean_prompt = re.sub(
        r"^\s*(?:(?:can|could|would|will)\s+you\s+)?(?:please\s+)?",
        "",
        clean_prompt,
        flags=re.IGNORECASE,
    )
    m = re.match(
        r"^(?:open|opened|launch|start|run|go to|visit|app|boapan|bopan|opan)\s+(.+?)\s*[.!?]*\s*$",
        clean_prompt,
        re.IGNORECASE,
    )
    if not m:
        return None
    raw = m.group(1).strip()
    if not raw:
        return None
    if raw.lower().startswith(("http://", "https://")) or re.match(r"^[a-z0-9.-]+\.[a-z]{2,}(?:/.*)?$", raw, re.I):
        return web_open.invoke({"url": raw})

    apps = list_installed_apps()

    def _is_known_app(part: str) -> bool:
        q = part.lower()
        return bool(
            q in APP_ALIASES
            or shutil.which(q)
            or any(a["name"].lower() == q or a["name"].lower().startswith(q) for a in apps)
        )

    parts = [p.strip() for p in re.split(r"\s*(?:,|and)\s*", raw, flags=re.IGNORECASE) if p.strip()]
    cleaned_parts = [
        re.sub(
            r"\b(the|my|app|application|software|program|website|site|please|now|sdg|for me|on my pc)\b",
            "",
            p,
            flags=re.IGNORECASE,
        ).strip()
        for p in parts
    ]
    cleaned_parts = [p for p in cleaned_parts if p]
    if not cleaned_parts or not all(_is_known_app(p) for p in cleaned_parts):
        return None
    results = [ultron.invoke({"app_name": p}) for p in cleaned_parts]
    return " ".join(results)


def run_once(agent, prompt: str, thread_id: str = "default") -> str:
    """Run a single prompt through the agent and return the final response."""
    fast = maybe_fast_app_launch(prompt)
    if fast is not None:
        return fast
    config = {"configurable": {"thread_id": thread_id}}
    try:
        result = agent.invoke({"messages": [("user", prompt)]}, config=config)
        return result["messages"][-1].content
    except Exception as exc:
        if "INVALID_CHAT_HISTORY" in str(exc) or "tool_calls" in str(exc):
            import uuid

            fresh_config = {"configurable": {"thread_id": f"{thread_id}-{uuid.uuid4().hex[:6]}"}}
            result = agent.invoke({"messages": [("user", prompt)]}, config=fresh_config)
            return result["messages"][-1].content
        return f"Error: {exc}"


def interactive_loop(agent, model_name: str, thread_id: str = "default") -> None:
    """Run an interactive CLI chat loop."""
    print(f"Ultron AI Agent ready (model: {model_name}, thread: {thread_id})")
    print(f"Workspace: {WORKSPACE_DIR}")
    print("Type 'exit' or 'quit' to stop.\n")

    while True:
        try:
            user_input = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nExiting.")
            break

        if not user_input:
            continue
        if user_input.lower() in {"exit", "quit"}:
            break

        response = run_once(agent, user_input, thread_id=thread_id)
        print(f"\nUltron: {response}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ultron Local AI Agent")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model name")
    parser.add_argument("--num-ctx", type=int, default=16384, help="Context window size")
    parser.add_argument("--thread", default="default", help="Conversation memory thread ID")
    parser.add_argument("--voice", action="store_true", help="Enable voice input/output")
    parser.add_argument("--web", action="store_true", help="Launch Iron Man HUD localhost web interface")
    parser.add_argument("--port", type=int, default=8765, help="Port for HUD web interface")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser in --web mode")
    parser.add_argument("--prompt", help="Run a single prompt and exit")
    args = parser.parse_args()

    agent = build_agent(model_name=args.model, num_ctx=args.num_ctx)
    if args.prompt:
        print(run_once(agent, args.prompt, thread_id=args.thread))
    elif args.web:
        try:
            wsl_url = ensure_wsl_mirage_server()
            print(f"Mirage WSL2 backend online at {wsl_url}")
        except Exception as exc:
            print(f"Warning: Mirage WSL2 pre-start skipped ({exc}); will retry on demand.")

        from web_ui import start_hud_server

        start_hud_server(
            agent,
            run_once,
            model_name=args.model,
            thread_id=args.thread,
            port=args.port,
            open_browser=not args.no_browser,
        )
    elif args.voice:
        from voice import listen, speak

        print(f"Ultron Voice Mode ready (model: {args.model}, thread: {args.thread})")
        while True:
            input("Press Enter to speak (Ctrl+C to exit)...")
            text = listen()
            if not text:
                continue
            print(f"You: {text}")
            if text.lower() in {"exit", "quit", "stop"}:
                break
            reply = run_once(agent, text, thread_id=args.thread)
            print(f"Ultron: {reply}")
            speak(reply)
    else:
        interactive_loop(agent, args.model, thread_id=args.thread)


if __name__ == "__main__":
    main()
