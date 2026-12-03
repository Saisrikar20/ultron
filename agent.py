"""Local AI Agent with Ollama, LangChain/LangGraph, and file-calling tools."""

import argparse
import os
from langchain_ollama import ChatOllama
from langgraph.prebuilt import create_react_agent
from tools import FILE_TOOLS, WORKSPACE_DIR

DEFAULT_MODEL = os.environ.get("OLLAMA_MODEL", "hermes3:8b")

SYSTEM_PROMPT = (
    "You are a helpful local AI assistant with access to file-management tools "
    f"sandboxed to: {WORKSPACE_DIR}\n"
    "Use the provided tools (list_files, read_file, write_file, search_files, delete_file) "
    "whenever the user asks to inspect, create, search, or modify files. "
    "Always verify file contents or directory listings with tools rather than guessing."
)


def build_agent(model_name: str = DEFAULT_MODEL, num_ctx: int = 16384):
    """Initialize ChatOllama tuned for 8GB VRAM + 32GB RAM and bind file tools."""
    llm = ChatOllama(
        model=model_name,
        temperature=0.1,
        num_ctx=num_ctx,
    )
    return create_react_agent(llm, tools=FILE_TOOLS, prompt=SYSTEM_PROMPT)


def run_once(agent, prompt: str) -> str:
    """Run a single prompt through the agent and return the final response."""
    result = agent.invoke({"messages": [("user", prompt)]})
    return result["messages"][-1].content


def interactive_loop(agent, model_name: str) -> None:
    """Run an interactive CLI chat loop."""
    print(f"Local AI Agent ready (model: {model_name})")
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
    parser = argparse.ArgumentParser(description="Local LangChain + Ollama File Agent")
    parser.add_argument("--model", default=DEFAULT_MODEL, help="Ollama model name")
    parser.add_argument("--num-ctx", type=int, default=16384, help="Context window size")
    parser.add_argument("--prompt", help="Run a single prompt and exit")
    args = parser.parse_args()

    agent = build_agent(model_name=args.model, num_ctx=args.num_ctx)
    if args.prompt:
        print(run_once(agent, args.prompt))
    else:
        interactive_loop(agent, args.model)


if __name__ == "__main__":
    main()
