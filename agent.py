"""Local AI Agent with Ollama, LangChain/LangGraph, and file-calling tools."""

import argparse
import os
import sqlite3
from pathlib import Path
from langchain_ollama import ChatOllama
from langgraph.checkpoint.memory import MemorySaver
from langgraph.prebuilt import create_react_agent
from mirage_wrapper import MIRAGE_TOOLS
from tools import FILE_TOOLS, WORKSPACE_DIR

try:
    from langgraph.checkpoint.sqlite import SqliteSaver
except ImportError:
    SqliteSaver = None

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "hermes3:8b")
MEMORY_DB_PATH = Path(__file__).resolve().parent / "ultron_memory.db"
ALL_TOOLS = [*FILE_TOOLS, *MIRAGE_TOOLS]

SYSTEM_PROMPT = (
    "You are Ultron, a helpful local AI assistant with access to file-management and app-launching tools "
    f"sandboxed to: {WORKSPACE_DIR}\n"
    "Use the provided tools (list_files, read_file, write_file, search_files, delete_file, ultron) "
    "whenever the user asks to inspect, create, search, or modify files, or launch applications. "
    "Always verify file contents or directory listings with tools rather than guessing."
)


def _get_checkpointer():
    """Return a persistent SQLite checkpointer if available, else in-memory."""
    if SqliteSaver is not None:
        conn = sqlite3.connect(str(MEMORY_DB_PATH), check_same_thread=False)
        return SqliteSaver(conn)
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


def run_once(agent, prompt: str, thread_id: str = "default") -> str:
    """Run a single prompt through the agent and return the final response."""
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


def interactive_loop(agent, model_name: str) -> None:
    """Run an interactive CLI chat loop."""
    print(f"Ultron AI Agent ready (model: {model_name})")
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

        response = run_once(agent, user_input)
        print(f"\nAgent: {response}\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Ultron Local AI Agent")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model name")
    parser.add_argument("--num-ctx", type=int, default=16384, help="Context window size")
    parser.add_argument("--thread", default="default", help="Conversation memory thread ID")
    parser.add_argument("--voice", action="store_true", help="Enable voice input/output")
    parser.add_argument("--web", action="store_true", help="Launch Iron Man HUD localhost web interface")
    parser.add_argument("--port", type=int, default=8765, help="Port for HUD web interface")
    parser.add_argument("--prompt", help="Run a single prompt and exit")
    args = parser.parse_args()

    agent = build_agent(model_name=args.model, num_ctx=args.num_ctx)
    if args.prompt:
        print(run_once(agent, args.prompt, thread_id=args.thread))
    elif args.web:
        from web_ui import start_hud_server

        start_hud_server(agent, run_once, model_name=args.model, thread_id=args.thread, port=args.port)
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
        interactive_loop(agent, args.model)


if __name__ == "__main__":
    main()
