"""Local SQLite + Ollama (nomic-embed-text) RAG engine for Ultron."""

from __future__ import annotations

import json
import math
import os
import sqlite3
from pathlib import Path
from typing import Any

from langchain_core.tools import tool
import ollama

BASE_DIR = Path(__file__).resolve().parent
WORKSPACE_DIR = BASE_DIR / "workspace"
RAG_DB_PATH = BASE_DIR / "ultron_rag.db"
EMBED_MODEL = os.environ.get("ULTRON_EMBED_MODEL", "nomic-embed-text:latest")
SUPPORTED_EXTS = {".md", ".txt", ".py", ".json", ".csv", ".log", ".yaml", ".yml", ".html"}


def _get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(RAG_DB_PATH))
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS chunks (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            source_path TEXT NOT NULL,
            mtime REAL NOT NULL,
            chunk_index INTEGER NOT NULL,
            content TEXT NOT NULL,
            embedding TEXT NOT NULL
        )
        """
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chunks_source ON chunks(source_path)")
    conn.commit()
    return conn


def _chunk_text(text: str, max_chars: int = 800, overlap: int = 120) -> list[str]:
    clean = text.strip()
    if not clean:
        return []
    chunks: list[str] = []
    start = 0
    length = len(clean)
    while start < length:
        end = min(length, start + max_chars)
        if end < length:
            nl = clean.rfind("\n", start + max_chars // 2, end)
            if nl > start:
                end = nl
        piece = clean[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= length:
            break
        start = max(end - overlap, start + 1)
    return chunks


def _embed_texts(texts: list[str]) -> list[list[float]]:
    if not texts:
        return []
    resp = ollama.embed(model=EMBED_MODEL, input=texts)
    embeddings = resp.get("embeddings") if isinstance(resp, dict) else getattr(resp, "embeddings", None)
    if not embeddings:
        raise RuntimeError(f"No embeddings returned from Ollama model '{EMBED_MODEL}'.")
    return [list(vec) for vec in embeddings]


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a))
    nb = math.sqrt(sum(y * y for y in b))
    if na == 0.0 or nb == 0.0:
        return 0.0
    return dot / (na * nb)


def get_rag_stats() -> dict[str, int]:
    """Return count of indexed files and chunks."""
    with _get_conn() as conn:
        row = conn.execute("SELECT COUNT(DISTINCT source_path), COUNT(*) FROM chunks").fetchone()
        return {"files": int(row[0] or 0), "chunks": int(row[1] or 0)}


def index_directory(folder_path: str | Path | None = None) -> dict[str, Any]:
    """Incrementally index text/markdown/code files from folder_path into SQLite."""
    default_dir = os.environ.get("OBSIDIAN_VAULT") or str(WORKSPACE_DIR)
    root = Path(folder_path).expanduser().resolve() if folder_path else Path(default_dir).resolve()
    if not root.exists() or not root.is_dir():
        raise FileNotFoundError(f"Folder not found: {root}")

    indexed_files = 0
    skipped_files = 0
    total_chunks = 0

    with _get_conn() as conn:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTS:
                continue
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                continue

            src = str(path)
            mtime = path.stat().st_mtime
            existing = conn.execute(
                "SELECT mtime FROM chunks WHERE source_path = ? LIMIT 1", (src,)
            ).fetchone()
            if existing and abs(float(existing[0]) - mtime) < 1e-6:
                skipped_files += 1
                continue

            try:
                text = path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            pieces = _chunk_text(text)
            conn.execute("DELETE FROM chunks WHERE source_path = ?", (src,))
            if not pieces:
                continue

            vectors = _embed_texts(pieces)
            conn.executemany(
                "INSERT INTO chunks (source_path, mtime, chunk_index, content, embedding) VALUES (?, ?, ?, ?, ?)",
                [(src, mtime, idx, piece, json.dumps(vec)) for idx, (piece, vec) in enumerate(zip(pieces, vectors))],
            )
            indexed_files += 1
            total_chunks += len(pieces)
        conn.commit()

    stats = get_rag_stats()
    return {
        "folder": str(root),
        "indexed_files": indexed_files,
        "skipped_files": skipped_files,
        "new_chunks": total_chunks,
        "total_files": stats["files"],
        "total_chunks": stats["chunks"],
    }


def search_rag(query: str, top_k: int = 5) -> list[dict[str, Any]]:
    """Semantic search over indexed chunks using cosine similarity."""
    if get_rag_stats()["chunks"] == 0:
        index_directory(WORKSPACE_DIR)
    if get_rag_stats()["chunks"] == 0:
        return []

    q_vec = _embed_texts([query])[0]
    scored: list[tuple[float, str, int, str]] = []
    with _get_conn() as conn:
        for src, idx, content, emb_json in conn.execute(
            "SELECT source_path, chunk_index, content, embedding FROM chunks"
        ):
            score = _cosine(q_vec, json.loads(emb_json))
            scored.append((score, src, int(idx), content))

    scored.sort(key=lambda item: item[0], reverse=True)
    return [
        {"score": round(score, 4), "source": src, "chunk": idx, "content": content}
        for score, src, idx, content in scored[:top_k]
    ]


@tool
def rag_index_folder(folder_path: str = "") -> str:
    """Index a local folder or Obsidian vault of Markdown/text/code files into Ultron's semantic RAG database."""
    try:
        res = index_directory(folder_path or None)
        return (
            f"Indexed {res['indexed_files']} file(s) ({res['new_chunks']} new chunks), "
            f"skipped {res['skipped_files']} unchanged from {res['folder']}. "
            f"Total RAG store: {res['total_files']} files, {res['total_chunks']} chunks."
        )
    except Exception as exc:
        return f"RAG indexing error: {exc}"


@tool
def rag_search(query: str, top_k: int = 5) -> str:
    """Semantically search indexed notes, Obsidian vault, and workspace documents using local embeddings."""
    try:
        hits = search_rag(query, top_k=top_k)
        if not hits:
            return "No indexed documents matched (RAG store is empty)."
        lines = []
        for i, h in enumerate(hits, start=1):
            lines.append(f"{i}. [{h['score']:.3f}] {h['source']} (chunk {h['chunk']})\n{h['content']}")
        return "\n\n---\n\n".join(lines)
    except Exception as exc:
        return f"RAG search error: {exc}"


@tool
def rag_stats() -> str:
    """Return the number of files and chunks currently indexed in Ultron's local RAG database."""
    stats = get_rag_stats()
    return f"RAG store ({EMBED_MODEL}): {stats['files']} files, {stats['chunks']} chunks."


RAG_TOOLS = [rag_index_folder, rag_search, rag_stats]
