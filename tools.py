"""Sandboxed file-calling tools for the local LangChain + Ollama agent."""

from datetime import datetime
import html
from pathlib import Path
import re
import urllib.parse
import urllib.request
from langchain_core.tools import tool

# All file operations are restricted to this directory.
WORKSPACE_DIR = Path(__file__).resolve().parent / "workspace"
WORKSPACE_DIR.mkdir(parents=True, exist_ok=True)


def _resolve_safe_path(relative_path: str) -> Path:
    """Resolve a relative path inside WORKSPACE_DIR, blocking path traversal."""
    target = (WORKSPACE_DIR / relative_path).resolve()
    if target != WORKSPACE_DIR and WORKSPACE_DIR not in target.parents:
        raise ValueError(f"Access denied: '{relative_path}' is outside the workspace.")
    return target


@tool
def list_files(directory: str = ".") -> str:
    """List files and subdirectories inside the workspace.

    Args:
        directory: Relative path inside the workspace (default: ".").
    """
    target = _resolve_safe_path(directory)
    if not target.exists():
        return f"Directory not found: {directory}"
    if not target.is_dir():
        return f"Not a directory: {directory}"

    entries = sorted(target.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    if not entries:
        return "(empty directory)"

    lines = []
    for entry in entries:
        prefix = "[DIR] " if entry.is_dir() else "[FILE]"
        lines.append(f"{prefix} {entry.relative_to(WORKSPACE_DIR)}")
    return "\n".join(lines)


@tool
def read_file(file_path: str) -> str:
    """Read and return the UTF-8 text contents of a file in the workspace.

    Args:
        file_path: Relative path to the file inside the workspace.
    """
    target = _resolve_safe_path(file_path)
    if not target.exists():
        return f"File not found: {file_path}"
    if not target.is_file():
        return f"Not a file: {file_path}"
    return target.read_text(encoding="utf-8")


@tool
def write_file(file_path: str, content: str) -> str:
    """Create or overwrite a text file in the workspace.

    Args:
        file_path: Relative path to the file inside the workspace.
        content: Full text content to write to the file.
    """
    target = _resolve_safe_path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(content, encoding="utf-8")
    return f"Successfully wrote {len(content)} characters to {file_path}."


@tool
def search_files(query: str, directory: str = ".") -> str:
    """Search for a case-insensitive text substring across files in the workspace.

    Args:
        query: Text to search for.
        directory: Relative subdirectory to search in (default: ".").
    """
    root = _resolve_safe_path(directory)
    if not root.exists() or not root.is_dir():
        return f"Directory not found: {directory}"

    matches = []
    q_lower = query.lower()
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        try:
            for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                if q_lower in line.lower():
                    rel = path.relative_to(WORKSPACE_DIR)
                    matches.append(f"{rel}:{lineno}: {line.strip()}")
        except (UnicodeDecodeError, OSError):
            continue

    return "\n".join(matches) if matches else f"No matches found for '{query}'."


@tool
def delete_file(file_path: str) -> str:
    """Delete a file from the workspace.

    Args:
        file_path: Relative path to the file inside the workspace.
    """
    target = _resolve_safe_path(file_path)
    if not target.exists():
        return f"File not found: {file_path}"
    if not target.is_file():
        return f"Not a file (cannot delete directories): {file_path}"
    target.unlink()
    return f"Deleted {file_path}."


@tool
def get_current_time() -> str:
    """Return the current local date and time."""
    return datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")


@tool
def web_search(query: str, max_results: int = 5) -> str:
    """Search the web using DuckDuckGo and return top results.

    Args:
        query: Search query string.
        max_results: Maximum number of results to return (default: 5).
    """
    url = "https://html.duckduckgo.com/html/?" + urllib.parse.urlencode({"q": query})
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        page = resp.read().decode("utf-8", errors="replace")

    links = re.findall(
        r'<a[^>]*class="result__a"[^>]*href="([^"]+)"[^>]*>(.*?)</a>',
        page,
        flags=re.DOTALL,
    )
    snippets = re.findall(
        r'<a[^>]*class="result__snippet"[^>]*>(.*?)</a>',
        page,
        flags=re.DOTALL,
    )
    if not links:
        return f"No web results found for '{query}'."

    lines = []
    for i, (href, raw_title) in enumerate(links[:max_results], start=1):
        title = html.unescape(re.sub(r"<[^>]+>", "", raw_title)).strip()
        snippet = ""
        if i - 1 < len(snippets):
            snippet = html.unescape(re.sub(r"<[^>]+>", "", snippets[i - 1])).strip()
        lines.append(f"{i}. {title}\n   URL: {href}\n   {snippet}")
    return "\n\n".join(lines)


FILE_TOOLS = [
    list_files,
    read_file,
    write_file,
    search_files,
    delete_file,
    get_current_time,
    web_search,
]
