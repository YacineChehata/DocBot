"""Persistance SQLite (bibliothèque standard, aucune dépendance).

Seul le code FILTRÉ (secrets retirés) est stocké : le code brut n'est jamais conservé.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL UNIQUE COLLATE NOCASE,
    name TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    is_public INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    progress INTEGER NOT NULL DEFAULT 0,
    step TEXT,
    error TEXT,
    project_doc TEXT,
    readme TEXT,
    diagram TEXT,
    redactions TEXT,
    llm TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS files (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    path TEXT NOT NULL,
    kind TEXT NOT NULL,
    language TEXT,
    content TEXT NOT NULL,
    lines INTEGER NOT NULL,
    structure TEXT,
    doc TEXT,
    doc_markdown TEXT,
    doc_status TEXT NOT NULL DEFAULT 'pending'
);
CREATE TABLE IF NOT EXISTS chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL,
    path TEXT NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    session_id TEXT NOT NULL,
    role TEXT NOT NULL,
    content TEXT NOT NULL,
    sources TEXT,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id);
CREATE INDEX IF NOT EXISTS idx_files_project ON files(project_id);
CREATE INDEX IF NOT EXISTS idx_chunks_project ON chunks(project_id);
CREATE INDEX IF NOT EXISTS idx_messages_session ON messages(project_id, session_id);
"""


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = get_settings().database_path
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as c:
        c.executescript(SCHEMA)


def _row(r: sqlite3.Row | None) -> dict[str, Any] | None:
    if r is None:
        return None
    d = dict(r)
    for key in ("project_doc", "redactions", "llm", "structure", "doc", "sources"):
        if key in d and d[key]:
            d[key] = json.loads(d[key])
    return d


# ---------- Utilisateurs ----------

def create_user(email: str, name: str, password_hash: str) -> int | None:
    """Retourne l'id du nouvel utilisateur, ou None si l'e-mail est déjà utilisé."""
    try:
        with connect() as c:
            cur = c.execute("INSERT INTO users (email, name, password_hash, created_at) VALUES (?,?,?,?)",
                            (email.strip().lower(), name.strip(), password_hash, now()))
            return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def get_user(user_id: int) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT id, email, name, created_at FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(r) if r else None


def get_user_by_email(email: str) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
        return dict(r) if r else None


# ---------- Projets ----------

def create_project(user_id: int, name: str, source: str, llm: dict) -> str:
    pid = uuid.uuid4().hex[:12]
    ts = now()
    with connect() as c:
        c.execute("INSERT INTO projects (id, user_id, name, source, llm, created_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                  (pid, user_id, name, source, json.dumps(llm), ts, ts))
    return pid


def update_project(pid: str, **fields: Any) -> None:
    for key in ("project_doc", "redactions", "llm"):
        if key in fields and fields[key] is not None and not isinstance(fields[key], str):
            fields[key] = json.dumps(fields[key], ensure_ascii=False)
    fields["updated_at"] = now()
    cols = ", ".join(f"{k} = ?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE projects SET {cols} WHERE id = ?", (*fields.values(), pid))


def get_project(pid: str) -> dict | None:
    with connect() as c:
        return _row(c.execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone())


def list_projects(user_id: int) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT p.id, p.name, p.source, p.status, p.progress, p.is_public, p.created_at, "
            "(SELECT COUNT(*) FROM files f WHERE f.project_id = p.id AND f.kind = 'code') AS code_files "
            "FROM projects p WHERE p.user_id = ? ORDER BY p.created_at DESC, p.rowid DESC", (user_id,)).fetchall()
        return [dict(r) for r in rows]


def delete_project(pid: str) -> bool:
    with connect() as c:
        return c.execute("DELETE FROM projects WHERE id = ?", (pid,)).rowcount > 0


# ---------- Fichiers ----------

def add_files(pid: str, files: list[dict]) -> None:
    with connect() as c:
        c.executemany(
            "INSERT INTO files (project_id, path, kind, language, content, lines, structure) VALUES (?,?,?,?,?,?,?)",
            [(pid, f["path"], f["kind"], f.get("language"), f["content"], f["lines"],
              json.dumps(f.get("structure"), ensure_ascii=False) if f.get("structure") else None) for f in files])


def get_files(pid: str, with_content: bool = True) -> list[dict]:
    cols = "*" if with_content else "id, project_id, path, kind, language, lines, doc, doc_status"
    with connect() as c:
        return [_row(r) for r in c.execute(f"SELECT {cols} FROM files WHERE project_id = ? ORDER BY path", (pid,))]


def get_file(pid: str, file_id: int) -> dict | None:
    with connect() as c:
        return _row(c.execute("SELECT * FROM files WHERE project_id = ? AND id = ?", (pid, file_id)).fetchone())


def update_file(file_id: int, doc: dict | None, doc_markdown: str, doc_status: str) -> None:
    with connect() as c:
        c.execute("UPDATE files SET doc = ?, doc_markdown = ?, doc_status = ? WHERE id = ?",
                  (json.dumps(doc, ensure_ascii=False) if doc else None, doc_markdown, doc_status, file_id))


# ---------- Index RAG ----------

def replace_chunks(pid: str, chunks: list[dict]) -> None:
    with connect() as c:
        c.execute("DELETE FROM chunks WHERE project_id = ?", (pid,))
        c.executemany("INSERT INTO chunks (project_id, source_type, path, title, text) VALUES (?,?,?,?,?)",
                      [(pid, ch["source_type"], ch["path"], ch["title"], ch["text"]) for ch in chunks])


def get_chunks(pid: str) -> list[dict]:
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM chunks WHERE project_id = ? ORDER BY id", (pid,))]


# ---------- Messages du chatbot ----------

def add_message(pid: str, session_id: str, role: str, content: str, sources: list | None = None) -> None:
    with connect() as c:
        c.execute("INSERT INTO messages (project_id, session_id, role, content, sources, created_at) VALUES (?,?,?,?,?,?)",
                  (pid, session_id, role, content, json.dumps(sources, ensure_ascii=False) if sources else None, now()))


def get_messages(pid: str, session_id: str, limit: int = 50) -> list[dict]:
    with connect() as c:
        rows = c.execute("SELECT * FROM (SELECT * FROM messages WHERE project_id = ? AND session_id = ? "
                         "ORDER BY id DESC LIMIT ?) ORDER BY id", (pid, session_id, limit)).fetchall()
        return [_row(r) for r in rows]
