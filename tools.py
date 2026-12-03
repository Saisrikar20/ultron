"""Sandboxed file-calling tools for the local LangChain + Ollama agent."""

from pathlib import Path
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


FILE_TOOLS = [list_files, read_file, write_file, search_files, delete_file]
