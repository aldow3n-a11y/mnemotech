"""
indexer.py — Mnemotech Project Indexer
Walks a project directory, parses source files, and stores everything
in SQLite + ChromaDB. Supports incremental re-indexing via checksums.
"""

import os
import sys
import time
from pathlib import Path
from typing import Optional

from parser import parse_project, ParsedFile, SUPPORTED_EXTENSIONS
from storage import MnemoStore, file_checksum, DEFAULT_DB_PATH, DEFAULT_CHROMA_PATH


def build_summary(parsed: ParsedFile) -> str:
    """Build a human-readable summary of a file for ChromaDB embedding."""
    lines = [f"File: {Path(parsed.path).name}"]

    if parsed.functions:
        fn_names = [f["name"] for f in parsed.functions[:20]]
        lines.append(f"Functions: {', '.join(fn_names)}")

    if parsed.classes:
        lines.append(f"Classes: {', '.join(parsed.classes[:10])}")

    if parsed.structs:
        lines.append(f"Structs: {', '.join(parsed.structs[:10])}")

    if parsed.defines:
        keys = list(parsed.defines.keys())[:15]
        lines.append(f"Defines: {', '.join(keys)}")

    if parsed.includes:
        lines.append(f"Includes: {', '.join(parsed.includes[:10])}")

    # Include a snippet of real code for better semantic context
    if parsed.raw_content:
        snippet = parsed.raw_content[:500].replace("\n", " ").strip()
        lines.append(f"Code snippet: {snippet}")

    return ". ".join(lines)


def build_symbol_list(parsed: ParsedFile) -> list[dict]:
    """Flatten all symbols from a ParsedFile into a uniform list."""
    symbols = []

    for fn in parsed.functions:
        symbols.append({
            "kind":   "function",
            "name":   fn["name"],
            "detail": fn.get("params", ""),
            "line":   fn.get("line")
        })

    for cls in parsed.classes:
        symbols.append({"kind": "class", "name": cls, "detail": None, "line": None})

    for struct in parsed.structs:
        symbols.append({"kind": "struct", "name": struct, "detail": None, "line": None})

    for name, value in parsed.defines.items():
        symbols.append({"kind": "define", "name": name, "detail": value, "line": None})

    for var in parsed.global_vars:
        symbols.append({"kind": "var", "name": var, "detail": None, "line": None})

    return symbols


class Indexer:
    def __init__(self, db_path: str = DEFAULT_DB_PATH,
                 chroma_path: str = DEFAULT_CHROMA_PATH):
        self.store = MnemoStore(db_path, chroma_path)

    def index_project(self, root_dir: str, project_name: str = None,
                      force: bool = False, verbose: bool = True) -> dict:
        """
        Index an entire project directory.
        Returns a summary dict with counts of new/updated/skipped files.
        """
        root_dir = Path(root_dir).resolve()
        project_name = project_name or root_dir.name

        if verbose:
            print(f"\n🔍 Indexing project '{project_name}' at {root_dir}")
            print(f"   DB:     {self.store.sql.db_path}")
            print(f"   Chroma: {self.store.chroma.files_col._client._path}")
            print()

        parsed_files = parse_project(root_dir, verbose=verbose)
        if not parsed_files:
            if verbose:
                print("  ⚠️  No supported files found.")
            return {"new": 0, "updated": 0, "skipped": 0, "errors": 0}

        stats = {"new": 0, "updated": 0, "skipped": 0, "errors": 0}
        t0 = time.time()

        # First pass: upsert all files to get their IDs
        file_map: dict[str, int] = {}
        for parsed in parsed_files:
            if parsed.error:
                stats["errors"] += 1
                if verbose:
                    print(f"  ✗ Error: {parsed.path}: {parsed.error}")
                continue

            checksum = file_checksum(parsed.raw_content)
            old_checksum = self.store.sql.get_file_checksum(parsed.path)

            if not force and old_checksum == checksum:
                stats["skipped"] += 1
                row = self.store.sql.get_file_by_path(parsed.path)
                if row:
                    file_map[parsed.path] = row["id"]
                continue

            is_new = old_checksum is None
            file_id = self.store.sql.upsert_file(
                path=parsed.path,
                extension=parsed.extension,
                line_count=parsed.line_count,
                checksum=checksum,
                project=project_name
            )
            file_map[parsed.path] = file_id

            if not is_new:
                self.store.sql.log_change(file_id, checksum)

            stats["new" if is_new else "updated"] += 1

        # Reload full file map (includes skipped files for dependency resolution)
        full_file_map = self.store.sql.get_all_file_map()

        # Second pass: index symbols and dependencies
        for parsed in parsed_files:
            if parsed.error or parsed.path not in file_map:
                continue

            file_id = file_map[parsed.path]
            symbols = build_symbol_list(parsed)
            summary = build_summary(parsed)

            # SQLite
            self.store.sql.upsert_symbols(file_id, symbols)
            self.store.sql.upsert_dependencies(
                file_id, parsed.includes, full_file_map
            )

            # ChromaDB
            self.store.chroma.upsert_file(
                file_id=file_id,
                path=parsed.path,
                content_summary=summary,
                metadata={
                    "project": project_name,
                    "extension": parsed.extension,
                    "line_count": parsed.line_count,
                    "function_count": len(parsed.functions)
                }
            )
            self.store.chroma.upsert_symbols(file_id, parsed.path, symbols)

        elapsed = round(time.time() - t0, 2)
        if verbose:
            print(f"\n✅ Done in {elapsed}s")
            print(f"   New: {stats['new']}  |  Updated: {stats['updated']}  "
                  f"|  Skipped: {stats['skipped']}  |  Errors: {stats['errors']}")
            print(f"   Store stats: {self.store.stats()}")

        return stats

    def close(self):
        self.store.close()


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Mnemotech Project Indexer")
    ap.add_argument("path", nargs="?", default=".", help="Project root directory")
    ap.add_argument("--name", help="Project name (defaults to folder name)")
    ap.add_argument("--force", action="store_true", help="Re-index everything, ignore checksums")
    ap.add_argument("--db", default=DEFAULT_DB_PATH, help="SQLite DB path")
    ap.add_argument("--chroma", default=DEFAULT_CHROMA_PATH, help="ChromaDB path")
    args = ap.parse_args()

    indexer = Indexer(db_path=args.db, chroma_path=args.chroma)
    indexer.index_project(args.path, project_name=args.name, force=args.force)
    indexer.close()
