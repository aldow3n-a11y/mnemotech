"""
unified_search.py — Mnemotech + QMD Unified Search
Merges codebase memory (SQLite + ChromaDB) with conversational memory (QMD)
into a single ranked result set. The core of the integration.

Result types:
  - code_symbol    → from SQLite/ChromaDB (exact symbols, functions, defines)
  - code_file      → from ChromaDB (relevant files by semantic similarity)
  - memory_session → from QMD (past debugging sessions, decisions, lessons)
"""

import json
from pathlib import Path
from typing import Optional

from storage import MnemoStore, DEFAULT_DB_PATH, DEFAULT_CHROMA_PATH
from tracer import DependencyTracer
from qmd_bridge import QMDBridge
from memory_writer import MemoryWriter


# ─── Unified Result Schema ────────────────────────────────────────────────────

def make_result(result_type: str, title: str, path: str = None,
                excerpt: str = None, score: float = None,
                metadata: dict = None, pointer: str = None) -> dict:
    return {
        "type":     result_type,
        "title":    title,
        "path":     path,
        "excerpt":  excerpt,
        "score":    round(score, 4) if score is not None else None,
        "metadata": metadata or {},
        "pointer":  pointer,   # Surgical fetch hint for agents
    }


# ─── Unified Search Engine ────────────────────────────────────────────────────

class UnifiedSearch:
    def __init__(self,
                 db_path: str = DEFAULT_DB_PATH,
                 chroma_path: str = DEFAULT_CHROMA_PATH,
                 openclaw_base: str = None,
                 agent_id: str = None):
        self.tracer  = DependencyTracer(db_path=db_path, chroma_path=chroma_path)
        self.bridge  = QMDBridge(openclaw_base=openclaw_base, agent_id=agent_id)
        self.writer  = MemoryWriter(bridge=self.bridge)

    # ── Primary Search ────────────────────────────────────────────────────────

    def search(self, query: str,
               n_code: int = 5,
               n_memory: int = 4,
               include_pointers: bool = True) -> dict:
        """
        THE main entry point. Searches both Mnemotech and QMD simultaneously,
        merges and re-ranks results.

        Returns a unified result set with:
          - code results (files + symbols from Mnemotech)
          - memory results (sessions + decisions from QMD)
          - merged top results ranked by relevance
          - surgical pointers for agent use
        """
        # ── Parallel search both systems ──────────────────────────────────────
        code_results   = self._search_code(query, n_code)
        memory_results = self._search_memory(query, n_memory)
        pointers       = self.tracer.get_pointers(query) if include_pointers else {}

        # ── Merge and rank ────────────────────────────────────────────────────
        all_results = code_results + memory_results
        all_results.sort(key=lambda x: x.get("score") or 0, reverse=True)

        # ── Build context summary for agent ──────────────────────────────────
        summary = self._build_context_summary(query, code_results, memory_results)

        return {
            "query":          query,
            "summary":        summary,
            "top_results":    all_results[:8],
            "code_results":   code_results,
            "memory_results": memory_results,
            "pointers":       pointers.get("pointers", []),
            "total_found":    len(all_results),
            "qmd_available":  self.bridge.is_available()
        }

    # ── Code Search ───────────────────────────────────────────────────────────

    def _search_code(self, query: str, n: int) -> list[dict]:
        results = []

        # Semantic file search
        file_hits = self.tracer.store.chroma.semantic_search_files(query, n)
        for hit in file_hits:
            meta  = hit.get("metadata", {})
            path  = meta.get("path", "")
            name  = Path(path).name if path else ""
            lines = meta.get("line_count", 0)
            fns   = meta.get("function_count", 0)
            results.append(make_result(
                result_type="code_file",
                title=f"{name}",
                path=path,
                excerpt=hit.get("document", "")[:300],
                score=hit.get("score", 0.5),
                metadata={
                    "project":        meta.get("project"),
                    "line_count":     lines,
                    "function_count": fns,
                    "extension":      meta.get("extension")
                },
                pointer=f"Fetch lines 1-50 of `{name}` for overview, or use keyword_search for specific symbols"
            ))

        # Symbol search
        sym_hits = self.tracer.store.chroma.semantic_search_symbols(query, n * 2)
        for hit in sym_hits:
            meta = hit.get("metadata", {})
            line = meta.get("line", 0)
            name = meta.get("name", "")
            kind = meta.get("kind", "symbol")
            path = meta.get("path", "")
            start = max(1, (line or 1) - 3)
            end   = (line or 1) + 15
            results.append(make_result(
                result_type="code_symbol",
                title=f"{kind}: {name}",
                path=path,
                excerpt=hit.get("document", ""),
                score=hit.get("score", 0.4),
                metadata={
                    "kind": kind,
                    "name": name,
                    "line": line,
                    "file": Path(path).name if path else ""
                },
                pointer=f"Fetch lines {start}-{end} of `{Path(path).name}` to see `{name}` in context"
            ))

        return results

    # ── Memory Search ─────────────────────────────────────────────────────────

    def _search_memory(self, query: str, n: int) -> list[dict]:
        results = []
        hits    = self.bridge.search(query, n_results=n)

        for hit in hits:
            results.append(make_result(
                result_type=f"memory_{hit.get('memory_type', 'session').replace('-', '_')}",
                title=hit.get("title", "Untitled Memory"),
                path=hit.get("file", ""),
                excerpt=hit.get("excerpt", ""),
                score=hit.get("score", 0.3),
                metadata={
                    "memory_type": hit.get("memory_type"),
                    "tags":        hit.get("tags", []),
                    "agent_path":  hit.get("agent_path"),
                    "source":      hit.get("source")
                },
                pointer=f"Read full memory at `{Path(hit.get('file', '')).name}`"
            ))

        return results

    # ── Context Summary ───────────────────────────────────────────────────────

    def _build_context_summary(self, query: str,
                                 code_results: list[dict],
                                 memory_results: list[dict]) -> str:
        """Build a human-readable summary for the agent."""
        parts = [f"Query: '{query}'"]

        if code_results:
            top_files   = [r["title"] for r in code_results if r["type"] == "code_file"][:3]
            top_symbols = [r["title"] for r in code_results if r["type"] == "code_symbol"][:3]
            if top_files:
                parts.append(f"Relevant files: {', '.join(top_files)}")
            if top_symbols:
                parts.append(f"Relevant symbols: {', '.join(top_symbols)}")
        else:
            parts.append("No matching code found in index.")

        if memory_results:
            top_mems = [r["title"] for r in memory_results[:3]]
            parts.append(f"Related memories: {', '.join(top_mems)}")
        else:
            parts.append("No related sessions or decisions found in memory.")

        return ". ".join(parts) + "."

    # ── Code + Memory Bundle ──────────────────────────────────────────────────

    def code_and_context(self, symbol_or_file: str,
                          project: str = None) -> dict:
        """
        Bundle: full dependency chain for a symbol PLUS relevant QMD memories.
        Returns both in one call for an agent to understand both the code structure
        and the history of decisions around it.
        """
        # Code side
        chain = self.tracer.get_full_chain(symbol_or_file)

        # Memory side — search for sessions that mention this symbol
        mem_hits = self.bridge.search(symbol_or_file, n_results=4)

        return {
            "symbol_or_file": symbol_or_file,
            "dependency_chain": chain,
            "related_memories": mem_hits,
            "memory_count":     len(mem_hits),
            "summary": (
                f"Found dependency chain for '{symbol_or_file}' "
                f"and {len(mem_hits)} related memory session(s)."
            )
        }

    # ── Write Wrappers ────────────────────────────────────────────────────────

    def save_debug_session(self, problem: str, root_cause: str,
                            fix_applied: str, files_changed: list[str],
                            symbols_involved: list[str] = None,
                            project: str = None) -> dict:
        path = self.writer.save_debug_session(
            problem=problem, root_cause=root_cause,
            fix_applied=fix_applied, files_changed=files_changed,
            symbols_involved=symbols_involved, project=project
        )
        return {"saved": True, "type": "debugging-session", "path": path}

    def save_decision(self, decision: str, rationale: str,
                       alternatives: list[str] = None,
                       outcome: str = None, lesson: str = None,
                       project: str = None) -> dict:
        path = self.writer.save_decision(
            decision=decision, rationale=rationale,
            alternatives_considered=alternatives,
            outcome=outcome, lesson=lesson, project=project
        )
        return {"saved": True, "type": "agent-decision", "path": path}

    def save_lesson(self, lesson: str, context: str,
                     do_this: str = None, not_this: str = None,
                     project: str = None) -> dict:
        path = self.writer.save_lesson(
            lesson=lesson, context=context,
            do_this=do_this, not_this=not_this, project=project
        )
        return {"saved": True, "type": "lesson-learned", "path": path}

    def save_chain_to_memory(self, symbol: str,
                              project: str = None) -> dict:
        chain = self.tracer.get_full_chain(symbol)
        return self.writer.auto_save_chain_result(chain, project=project)

    def save_overview_to_memory(self, project: str = None,
                                  notes: str = None) -> dict:
        overview = self.tracer.project_overview(project)
        return self.writer.auto_save_overview(overview, project=project, notes=notes)

    # ── Recall ────────────────────────────────────────────────────────────────

    def recall(self, query: str, memory_type: str = None,
               n: int = 6) -> list[dict]:
        """
        Pure QMD recall — search only conversational memory, not code.
        Optionally filter by memory type: 'debug', 'decision', 'lesson', 'overview'
        """
        hits = self.bridge.search(query, n_results=n * 2)

        if memory_type:
            type_map = {
                "debug":    "debugging-session",
                "decision": "agent-decision",
                "lesson":   "lesson-learned",
                "overview": "project-overview",
            }
            filter_type = type_map.get(memory_type, memory_type)
            hits = [h for h in hits if h.get("memory_type") == filter_type]

        return hits[:n]

    def close(self):
        self.tracer.close()


if __name__ == "__main__":
    engine = UnifiedSearch()
    result = engine.search("mecanum wheel strafing")
    print(json.dumps({
        "summary":      result["summary"],
        "total_found":  result["total_found"],
        "top_results":  [{"type": r["type"], "title": r["title"],
                          "pointer": r["pointer"]} for r in result["top_results"][:5]],
        "qmd_available": result["qmd_available"]
    }, indent=2))
    engine.close()
