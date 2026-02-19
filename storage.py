"""
storage.py — Mnemotech Storage Layer
SQLite for structured relationships + ChromaDB for semantic search.
"""

import sqlite3
import hashlib
import json
import os
from pathlib import Path
from typing import Optional
from datetime import datetime

import chromadb
from chromadb.utils import embedding_functions


# ─── Configuration ────────────────────────────────────────────────────────────

DEFAULT_DB_PATH     = os.environ.get("MNEMOTECH_DB", "./mnemotech.db")
DEFAULT_CHROMA_PATH = os.environ.get("MNEMOTECH_CHROMA", "./mnemotech_chroma")
EMBED_MODEL         = os.environ.get("MNEMOTECH_EMBED_MODEL", "all-MiniLM-L6-v2")


# ─── SQLite Schema ────────────────────────────────────────────────────────────

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS files (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    path        TEXT    UNIQUE NOT NULL,
    extension   TEXT    NOT NULL,
    line_count  INTEGER DEFAULT 0,
    checksum    TEXT,
    indexed_at  TEXT    NOT NULL,
    project     TEXT
);

CREATE TABLE IF NOT EXISTS symbols (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id     INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    kind        TEXT    NOT NULL,   -- 'function' | 'class' | 'struct' | 'define' | 'var'
    name        TEXT    NOT NULL,
    detail      TEXT,               -- params for functions, value for defines
    line        INTEGER
);

CREATE TABLE IF NOT EXISTS dependencies (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    from_file   INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    to_file     INTEGER REFERENCES files(id) ON DELETE SET NULL,
    raw_include TEXT    NOT NULL,   -- the literal #include string
    resolved    BOOLEAN DEFAULT 0
);

CREATE TABLE IF NOT EXISTS change_log (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    file_id     INTEGER NOT NULL REFERENCES files(id) ON DELETE CASCADE,
    changed_at  TEXT    NOT NULL,
    checksum    TEXT,
    note        TEXT
);

CREATE VIRTUAL TABLE IF NOT EXISTS symbols_fts USING fts5(
    name,
    detail,
    kind,
    file_path,
    content='',
    tokenize='unicode61'
);

CREATE INDEX IF NOT EXISTS idx_symbols_name    ON symbols(name);
CREATE INDEX IF NOT EXISTS idx_symbols_file    ON symbols(file_id);
CREATE INDEX IF NOT EXISTS idx_deps_from       ON dependencies(from_file);
CREATE INDEX IF NOT EXISTS idx_deps_to         ON dependencies(to_file);
"""


# ─── SQLite Manager ───────────────────────────────────────────────────────────

class SQLiteStore:
    def __init__(self, db_path: str = DEFAULT_DB_PATH):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self):
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self):
        self.conn.close()

    # ── Files ────────────────────────────────────────────────────────────────

    def upsert_file(self, path: str, extension: str, line_count: int,
                    checksum: str, project: str = None) -> int:
        now = datetime.utcnow().isoformat()
        cur = self.conn.execute(
            """INSERT INTO files (path, extension, line_count, checksum, indexed_at, project)
               VALUES (?, ?, ?, ?, ?, ?)
               ON CONFLICT(path) DO UPDATE SET
                   extension=excluded.extension,
                   line_count=excluded.line_count,
                   checksum=excluded.checksum,
                   indexed_at=excluded.indexed_at,
                   project=excluded.project""",
            (path, extension, line_count, checksum, now, project)
        )
        self.conn.commit()
        row = self.conn.execute("SELECT id FROM files WHERE path=?", (path,)).fetchone()
        return row["id"]

    def get_file_by_path(self, path: str) -> Optional[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM files WHERE path=?", (path,)
        ).fetchone()

    def get_file_checksum(self, path: str) -> Optional[str]:
        row = self.conn.execute(
            "SELECT checksum FROM files WHERE path=?", (path,)
        ).fetchone()
        return row["checksum"] if row else None

    def list_files(self, project: str = None) -> list[sqlite3.Row]:
        if project:
            return self.conn.execute(
                "SELECT * FROM files WHERE project=? ORDER BY path", (project,)
            ).fetchall()
        return self.conn.execute("SELECT * FROM files ORDER BY path").fetchall()

    # ── Symbols ──────────────────────────────────────────────────────────────

    def upsert_symbols(self, file_id: int, symbols: list[dict]):
        """Replace all symbols for a file."""
        self.conn.execute("DELETE FROM symbols WHERE file_id=?", (file_id,))
        for sym in symbols:
            self.conn.execute(
                "INSERT INTO symbols (file_id, kind, name, detail, line) VALUES (?,?,?,?,?)",
                (file_id, sym["kind"], sym["name"], sym.get("detail"), sym.get("line"))
            )
        self.conn.commit()

    def search_symbols_fts(self, query: str, limit: int = 20) -> list[dict]:
        """Fast FTS5 keyword search across all symbol names."""
        rows = self.conn.execute(
            """SELECT s.name, s.kind, s.detail, s.line, f.path
               FROM symbols s
               JOIN files f ON f.id = s.file_id
               WHERE s.name LIKE ? OR s.detail LIKE ?
               ORDER BY s.name
               LIMIT ?""",
            (f"%{query}%", f"%{query}%", limit)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_symbols_for_file(self, file_id: int) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM symbols WHERE file_id=? ORDER BY line", (file_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Dependencies ─────────────────────────────────────────────────────────

    def upsert_dependencies(self, file_id: int, includes: list[str],
                             all_files: dict[str, int]):
        """Store #include relationships. Resolves to file_id where possible."""
        self.conn.execute("DELETE FROM dependencies WHERE from_file=?", (file_id,))
        for raw_inc in includes:
            # Try to resolve: match filename against indexed files
            inc_name = Path(raw_inc).name
            resolved_id = None
            resolved = False
            for known_path, known_id in all_files.items():
                if Path(known_path).name == inc_name:
                    resolved_id = known_id
                    resolved = True
                    break
            self.conn.execute(
                """INSERT INTO dependencies (from_file, to_file, raw_include, resolved)
                   VALUES (?, ?, ?, ?)""",
                (file_id, resolved_id, raw_inc, resolved)
            )
        self.conn.commit()

    def get_direct_dependencies(self, file_id: int) -> list[dict]:
        rows = self.conn.execute(
            """SELECT d.raw_include, d.resolved, f.path as resolved_path
               FROM dependencies d
               LEFT JOIN files f ON f.id = d.to_file
               WHERE d.from_file=?""",
            (file_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    def get_dependents(self, file_id: int) -> list[dict]:
        """Which files include this file? (reverse lookup)"""
        rows = self.conn.execute(
            """SELECT f.path, f.id
               FROM dependencies d
               JOIN files f ON f.id = d.from_file
               WHERE d.to_file=?""",
            (file_id,)
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Change Log ───────────────────────────────────────────────────────────

    def log_change(self, file_id: int, checksum: str, note: str = None):
        self.conn.execute(
            "INSERT INTO change_log (file_id, changed_at, checksum, note) VALUES (?,?,?,?)",
            (file_id, datetime.utcnow().isoformat(), checksum, note)
        )
        self.conn.commit()

    def get_change_history(self, file_id: int, limit: int = 10) -> list[dict]:
        rows = self.conn.execute(
            "SELECT * FROM change_log WHERE file_id=? ORDER BY changed_at DESC LIMIT ?",
            (file_id, limit)
        ).fetchall()
        return [dict(r) for r in rows]

    # ── Utilities ────────────────────────────────────────────────────────────

    def get_all_file_map(self) -> dict[str, int]:
        """Return {path: file_id} for all indexed files."""
        rows = self.conn.execute("SELECT path, id FROM files").fetchall()
        return {r["path"]: r["id"] for r in rows}

    def stats(self) -> dict:
        return {
            "files":        self.conn.execute("SELECT COUNT(*) FROM files").fetchone()[0],
            "symbols":      self.conn.execute("SELECT COUNT(*) FROM symbols").fetchone()[0],
            "dependencies": self.conn.execute("SELECT COUNT(*) FROM dependencies").fetchone()[0],
            "resolved_deps":self.conn.execute("SELECT COUNT(*) FROM dependencies WHERE resolved=1").fetchone()[0],
        }


# ─── ChromaDB Store ───────────────────────────────────────────────────────────

class ChromaStore:
    def __init__(self, chroma_path: str = DEFAULT_CHROMA_PATH,
                 embed_model: str = EMBED_MODEL):
        Path(chroma_path).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=chroma_path)
        self.ef = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=embed_model
        )
        # Two collections: one for file-level summaries, one for symbols
        self.files_col = self.client.get_or_create_collection(
            name="file_summaries",
            embedding_function=self.ef,
            metadata={"hnsw:space": "cosine"}
        )
        self.symbols_col = self.client.get_or_create_collection(
            name="symbols",
            embedding_function=self.ef,
            metadata={"hnsw:space": "cosine"}
        )

    def upsert_file(self, file_id: int, path: str, content_summary: str,
                    metadata: dict = None):
        meta = {"file_id": file_id, "path": path, **(metadata or {})}
        self.files_col.upsert(
            ids=[f"file_{file_id}"],
            documents=[content_summary],
            metadatas=[meta]
        )

    def upsert_symbols(self, file_id: int, path: str, symbols: list[dict]):
        if not symbols:
            return
        ids, docs, metas = [], [], []
        for sym in symbols:
            sym_id = f"sym_{file_id}_{sym['kind']}_{sym['name']}"
            doc = f"{sym['kind']} {sym['name']}"
            if sym.get("detail"):
                doc += f" {sym['detail']}"
            ids.append(sym_id)
            docs.append(doc)
            metas.append({
                "file_id": file_id,
                "path": path,
                "kind": sym["kind"],
                "name": sym["name"],
                "line": sym.get("line", 0)
            })
        self.symbols_col.upsert(ids=ids, documents=docs, metadatas=metas)

    def semantic_search_files(self, query: str, n_results: int = 5) -> list[dict]:
        results = self.files_col.query(
            query_texts=[query],
            n_results=min(n_results, self.files_col.count() or 1)
        )
        return self._format_results(results)

    def semantic_search_symbols(self, query: str, n_results: int = 10) -> list[dict]:
        count = self.symbols_col.count()
        if count == 0:
            return []
        results = self.symbols_col.query(
            query_texts=[query],
            n_results=min(n_results, count)
        )
        return self._format_results(results)

    def delete_file(self, file_id: int):
        try:
            self.files_col.delete(ids=[f"file_{file_id}"])
        except Exception:
            pass

    def _format_results(self, results) -> list[dict]:
        out = []
        if not results or not results.get("ids"):
            return out
        ids      = results["ids"][0]
        docs     = results["documents"][0]
        metas    = results["metadatas"][0]
        distances = results.get("distances", [[]])[0]
        for i, doc_id in enumerate(ids):
            out.append({
                "id":       doc_id,
                "document": docs[i],
                "metadata": metas[i],
                "score":    round(1 - distances[i], 4) if distances else None
            })
        return out

    def stats(self) -> dict:
        return {
            "file_summaries": self.files_col.count(),
            "symbols":        self.symbols_col.count()
        }


# ─── Combined Store ───────────────────────────────────────────────────────────

class MnemoStore:
    """Unified interface combining SQLite + ChromaDB."""

    def __init__(self, db_path: str = DEFAULT_DB_PATH,
                 chroma_path: str = DEFAULT_CHROMA_PATH):
        self.sql    = SQLiteStore(db_path)
        self.chroma = ChromaStore(chroma_path)

    def close(self):
        self.sql.close()

    def stats(self) -> dict:
        return {
            "sqlite": self.sql.stats(),
            "chroma": self.chroma.stats()
        }


def file_checksum(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8", errors="replace")).hexdigest()[:16]


if __name__ == "__main__":
    store = MnemoStore()
    print("Store stats:", json.dumps(store.stats(), indent=2))
    store.close()
