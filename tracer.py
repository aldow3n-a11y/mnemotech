"""
tracer.py — Mnemotech Dependency Tracer
The "what breaks if I change X?" engine.
Walks the SQLite knowledge graph to find full dependency chains.
"""

import json
from pathlib import Path
from collections import deque
from typing import Optional

from storage import MnemoStore, DEFAULT_DB_PATH, DEFAULT_CHROMA_PATH


class DependencyTracer:
    def __init__(self, db_path: str = DEFAULT_DB_PATH,
                 chroma_path: str = DEFAULT_CHROMA_PATH):
        self.store = MnemoStore(db_path, chroma_path)

    # ── Core Graph Traversal ──────────────────────────────────────────────────

    def get_impact_chain(self, file_path: str, max_depth: int = 10) -> dict:
        """
        Given a file path, return everything that depends on it (downstream impact).
        'If I change file X, which files will be affected?'
        """
        row = self._resolve_file(file_path)
        if not row:
            return {"error": f"File not indexed: {file_path}"}

        root_id   = row["id"]
        root_path = row["path"]

        visited  = {}   # file_id -> {path, depth, dependents}
        queue    = deque([(root_id, 0)])
        impacted = []

        while queue:
            current_id, depth = queue.popleft()
            if current_id in visited or depth > max_depth:
                continue
            visited[current_id] = True

            dependents = self.store.sql.get_dependents(current_id)
            for dep in dependents:
                dep_id   = dep["id"]
                dep_path = dep["path"]
                impacted.append({
                    "path":  dep_path,
                    "name":  Path(dep_path).name,
                    "depth": depth + 1
                })
                if dep_id not in visited:
                    queue.append((dep_id, depth + 1))

        return {
            "root":     root_path,
            "impacted": sorted(impacted, key=lambda x: (x["depth"], x["name"])),
            "count":    len(impacted)
        }

    def get_dependency_chain(self, file_path: str, max_depth: int = 10) -> dict:
        """
        Given a file, return everything it depends on (upstream dependencies).
        'What does file X need to compile?'
        """
        row = self._resolve_file(file_path)
        if not row:
            return {"error": f"File not indexed: {file_path}"}

        root_id   = row["id"]
        root_path = row["path"]

        visited = {}
        queue   = deque([(root_id, 0)])
        deps    = []

        while queue:
            current_id, depth = queue.popleft()
            if current_id in visited or depth > max_depth:
                continue
            visited[current_id] = True

            direct_deps = self.store.sql.get_direct_dependencies(current_id)
            for d in direct_deps:
                deps.append({
                    "raw_include":    d["raw_include"],
                    "resolved":       bool(d["resolved"]),
                    "resolved_path":  d.get("resolved_path"),
                    "depth":          depth + 1
                })
                if d["resolved"] and d.get("resolved_path"):
                    dep_row = self.store.sql.get_file_by_path(d["resolved_path"])
                    if dep_row and dep_row["id"] not in visited:
                        queue.append((dep_row["id"], depth + 1))

        return {
            "root":         root_path,
            "dependencies": sorted(deps, key=lambda x: (x["depth"], x["raw_include"])),
            "count":        len(deps)
        }

    def get_full_chain(self, symbol_name: str) -> dict:
        """
        Given a symbol name (function, define, variable), find which file defines it
        and return both upstream dependencies AND downstream impact.
        The main entry point for: 'what does changing MECANUM_SPEED affect?'
        """
        # First find the symbol
        symbols = self.store.sql.search_symbols_fts(symbol_name, limit=5)
        if not symbols:
            return {"error": f"Symbol '{symbol_name}' not found in index."}

        # Pick the best match (exact match preferred)
        best = next((s for s in symbols if s["name"] == symbol_name), symbols[0])
        file_path = best["path"]

        upstream   = self.get_dependency_chain(file_path)
        downstream = self.get_impact_chain(file_path)

        return {
            "symbol":      symbol_name,
            "defined_in":  file_path,
            "kind":        best["kind"],
            "line":        best.get("line"),
            "detail":      best.get("detail"),
            "upstream":    upstream,
            "downstream":  downstream,
            "summary":     self._narrative_summary(symbol_name, best, upstream, downstream)
        }

    # ── Semantic Search ───────────────────────────────────────────────────────

    def semantic_search(self, query: str, n_files: int = 5,
                        n_symbols: int = 8) -> dict:
        """
        Ask a natural language question and get relevant files + symbols back.
        'How does the robot handle movement?'
        """
        file_results   = self.store.chroma.semantic_search_files(query, n_files)
        symbol_results = self.store.chroma.semantic_search_symbols(query, n_symbols)

        return {
            "query":   query,
            "files":   file_results,
            "symbols": symbol_results
        }

    def keyword_search(self, keyword: str, limit: int = 20) -> list[dict]:
        """
        Exact keyword search using SQLite FTS5.
        Best for: specific variable names, pin numbers, exact function names.
        """
        return self.store.sql.search_symbols_fts(keyword, limit=limit)

    # ── Pointer Generation ────────────────────────────────────────────────────

    def get_pointers(self, query: str) -> dict:
        """
        The core Pointer-Based RAG method.
        Returns lightweight pointers (file + line ranges) for an agent to fetch precisely.
        The agent gets metadata first, then requests only what it needs.
        """
        semantic = self.store.chroma.semantic_search_files(query, n_results=5)
        symbol_hits = self.store.chroma.semantic_search_symbols(query, n_results=10)

        pointers = []

        for hit in semantic:
            meta = hit.get("metadata", {})
            file_path = meta.get("path", "")
            if not file_path:
                continue
            row = self.store.sql.get_file_by_path(file_path)
            if not row:
                continue
            syms = self.store.sql.get_symbols_for_file(row["id"])
            pointers.append({
                "type":       "file",
                "path":       file_path,
                "name":       Path(file_path).name,
                "score":      hit.get("score"),
                "line_count": meta.get("line_count", 0),
                "functions":  [s["name"] for s in syms if s["kind"] == "function"][:10],
                "suggestion": f"Fetch lines 1-{min(50, meta.get('line_count', 50))} for overview"
            })

        seen_paths = {p["path"] for p in pointers}
        for hit in symbol_hits:
            meta = hit.get("metadata", {})
            file_path = meta.get("path", "")
            if file_path in seen_paths:
                continue
            line = meta.get("line", 0)
            start = max(1, (line or 1) - 5)
            end   = (line or 1) + 20
            pointers.append({
                "type":       "symbol",
                "path":       file_path,
                "name":       Path(file_path).name,
                "symbol":     meta.get("name"),
                "kind":       meta.get("kind"),
                "score":      hit.get("score"),
                "line":       line,
                "suggestion": f"Fetch lines {start}-{end} for context around '{meta.get('name')}'"
            })

        return {
            "query":    query,
            "pointers": sorted(pointers, key=lambda x: -(x.get("score") or 0)),
            "note":     "Use 'suggestion' field to fetch only what you need."
        }

    # ── Project Overview ──────────────────────────────────────────────────────

    def project_overview(self, project: str = None) -> dict:
        """High-level project stats — good for an agent's first call."""
        files = self.store.sql.list_files(project)
        total_lines = sum(f["line_count"] for f in files)

        ext_counts: dict[str, int] = {}
        for f in files:
            ext_counts[f["extension"]] = ext_counts.get(f["extension"], 0) + 1

        stats = self.store.sql.stats()

        return {
            "project":     project or "all",
            "file_count":  len(files),
            "total_lines": total_lines,
            "by_extension": ext_counts,
            "symbols":     stats["symbols"],
            "dependencies": stats["dependencies"],
            "resolved_deps": stats["resolved_deps"],
        }

    # ── Helpers ───────────────────────────────────────────────────────────────

    def _resolve_file(self, path_hint: str):
        """Try to find a file by full path or just filename."""
        row = self.store.sql.get_file_by_path(path_hint)
        if row:
            return row
        # Try matching by filename
        name = Path(path_hint).name
        all_files = self.store.sql.list_files()
        for f in all_files:
            if Path(f["path"]).name == name:
                return f
        return None

    def _narrative_summary(self, symbol: str, sym_info: dict,
                            upstream: dict, downstream: dict) -> str:
        up_count   = upstream.get("count", 0)
        down_count = downstream.get("count", 0)
        file_name  = Path(sym_info["path"]).name if sym_info.get("path") else "unknown"

        parts = [
            f"'{symbol}' is a {sym_info['kind']} defined in {file_name}",
        ]
        if sym_info.get("line"):
            parts[0] += f" at line {sym_info['line']}"
        if sym_info.get("detail"):
            parts.append(f"Signature/value: {sym_info['detail']}")

        if up_count:
            up_files = [Path(d["resolved_path"]).name
                        for d in upstream.get("dependencies", [])
                        if d.get("resolved_path")][:5]
            parts.append(
                f"It depends on {up_count} upstream file(s): {', '.join(up_files) or 'see full list'}"
            )
        else:
            parts.append("It has no tracked upstream dependencies.")

        if down_count:
            down_files = [Path(d["path"]).name for d in downstream.get("impacted", [])][:5]
            parts.append(
                f"Changing it could impact {down_count} downstream file(s): "
                f"{', '.join(down_files) or 'see full list'}"
            )
        else:
            parts.append("No downstream files depend on this file.")

        return ". ".join(parts) + "."

    def close(self):
        self.store.close()


if __name__ == "__main__":
    import argparse

    ap = argparse.ArgumentParser(description="Mnemotech Dependency Tracer")
    sub = ap.add_subparsers(dest="cmd")

    p_chain   = sub.add_parser("chain",    help="Full chain for a symbol")
    p_impact  = sub.add_parser("impact",   help="What files does changing X affect?")
    p_deps    = sub.add_parser("deps",     help="What does X depend on?")
    p_search  = sub.add_parser("search",   help="Semantic search")
    p_keyword = sub.add_parser("keyword",  help="Keyword search")
    p_ptr     = sub.add_parser("pointers", help="Get pointers for a query")
    p_over    = sub.add_parser("overview", help="Project overview")

    for p in [p_chain, p_keyword]:
        p.add_argument("term", help="Symbol name or keyword")
    for p in [p_impact, p_deps]:
        p.add_argument("file", help="File path or filename")
    for p in [p_search, p_ptr]:
        p.add_argument("query", help="Natural language query")
    p_over.add_argument("--project", default=None)

    ap.add_argument("--db",     default=DEFAULT_DB_PATH)
    ap.add_argument("--chroma", default=DEFAULT_CHROMA_PATH)
    args = ap.parse_args()

    tracer = DependencyTracer(db_path=args.db, chroma_path=args.chroma)

    result = {}
    if args.cmd == "chain":
        result = tracer.get_full_chain(args.term)
    elif args.cmd == "impact":
        result = tracer.get_impact_chain(args.file)
    elif args.cmd == "deps":
        result = tracer.get_dependency_chain(args.file)
    elif args.cmd == "search":
        result = tracer.semantic_search(args.query)
    elif args.cmd == "keyword":
        result = tracer.keyword_search(args.keyword)
    elif args.cmd == "pointers":
        result = tracer.get_pointers(args.query)
    elif args.cmd == "overview":
        result = tracer.project_overview(args.project)
    else:
        ap.print_help()

    print(json.dumps(result, indent=2))
    tracer.close()
