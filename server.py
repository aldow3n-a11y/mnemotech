"""
server.py — Mnemotech MCP Server
Exposes Mnemotech tools to Antigravity (and any MCP-compatible agent)
via the Model Context Protocol. Works on Linux and Windows.

Usage:
    python server.py                        # stdio mode (default, for Antigravity)
    python server.py --transport sse        # SSE mode for browser-based agents
    python server.py --transport sse --port 8765
"""

import json
import sys
import os
import argparse
from pathlib import Path

# Ensure local imports work regardless of cwd
sys.path.insert(0, str(Path(__file__).parent))

from mcp.server.fastmcp import FastMCP
from tracer import DependencyTracer
from indexer import Indexer
from storage import DEFAULT_DB_PATH, DEFAULT_CHROMA_PATH
from unified_search import UnifiedSearch


# ─── Server Init ──────────────────────────────────────────────────────────────

mcp = FastMCP(
    name="mnemotech",
    instructions=(
        "Mnemotech is a unified codebase + memory system. "
        "WORKFLOW: Call 'unified_search' or 'get_pointers' first to find relevant code and memories. "
        "Use 'full_chain' to understand impact of changing any symbol. "
        "Use 'code_and_context' to get both code structure AND past decisions in one call. "
        "Save important findings with 'save_to_memory'. "
        "Use 'recall_decisions' to search past debugging sessions and agent decisions."
    )
)

DB_PATH          = os.environ.get("MNEMOTECH_DB",         DEFAULT_DB_PATH)
CHROMA_PATH      = os.environ.get("MNEMOTECH_CHROMA",     DEFAULT_CHROMA_PATH)
OPENCLAW_BASE    = os.environ.get("MNEMOTECH_OPENCLAW",   None)
QMD_AGENT_ID     = os.environ.get("MNEMOTECH_AGENT_ID",   None)

def get_tracer() -> DependencyTracer:
    return DependencyTracer(db_path=DB_PATH, chroma_path=CHROMA_PATH)

def get_unified() -> UnifiedSearch:
    return UnifiedSearch(
        db_path=DB_PATH,
        chroma_path=CHROMA_PATH,
        openclaw_base=OPENCLAW_BASE,
        agent_id=QMD_AGENT_ID
    )


# ─── Tools ────────────────────────────────────────────────────────────────────

@mcp.tool()
def get_pointers(query: str) -> str:
    """
    PRIMARY ENTRY POINT. Given a natural language query, return lightweight
    pointers (file paths + line suggestions) so you can fetch only what you need.
    Always call this before reading raw file contents.

    Args:
        query: What you're looking for. E.g. 'mecanum wheel strafing logic'
    """
    tracer = get_tracer()
    try:
        result = tracer.get_pointers(query)
        return json.dumps(result, indent=2)
    finally:
        tracer.close()


@mcp.tool()
def full_chain(symbol_name: str) -> str:
    """
    Get the complete dependency chain for a symbol (function, variable, #define).
    Returns: where it's defined, what it depends on, and what will break if you change it.

    Args:
        symbol_name: The exact or approximate name. E.g. 'MECANUM_SPEED', 'strafe_move', 'GPIO_NUM_4'
    """
    tracer = get_tracer()
    try:
        result = tracer.get_full_chain(symbol_name)
        return json.dumps(result, indent=2)
    finally:
        tracer.close()


@mcp.tool()
def impact_analysis(file_name: str) -> str:
    """
    'What files will break if I change this file?'
    Returns all downstream dependents sorted by depth in the dependency graph.

    Args:
        file_name: File path or just the filename. E.g. 'Esp32Config.h' or 'MotorControl.cpp'
    """
    tracer = get_tracer()
    try:
        result = tracer.get_impact_chain(file_name)
        return json.dumps(result, indent=2)
    finally:
        tracer.close()


@mcp.tool()
def upstream_deps(file_name: str) -> str:
    """
    'What does this file depend on to compile?'
    Returns all upstream includes/dependencies resolved to their file paths.

    Args:
        file_name: File path or just the filename. E.g. 'MotorControl.cpp'
    """
    tracer = get_tracer()
    try:
        result = tracer.get_dependency_chain(file_name)
        return json.dumps(result, indent=2)
    finally:
        tracer.close()


@mcp.tool()
def semantic_search(query: str, n_files: int = 5, n_symbols: int = 8) -> str:
    """
    Natural language semantic search across the codebase.
    Use for conceptual questions like 'how does the robot handle movement?' or
    'where is the safety protocol logic?'

    Args:
        query:     Natural language question or description
        n_files:   Max number of relevant files to return (default 5)
        n_symbols: Max number of relevant symbols to return (default 8)
    """
    tracer = get_tracer()
    try:
        result = tracer.semantic_search(query, n_files=n_files, n_symbols=n_symbols)
        return json.dumps(result, indent=2)
    finally:
        tracer.close()


@mcp.tool()
def keyword_search(keyword: str, limit: int = 20) -> str:
    """
    Fast exact keyword search using SQLite FTS5.
    Use for specific variable names, pin numbers, function names, or #define values.
    Much faster and more precise than semantic search for exact matches.

    Args:
        keyword: The exact term to search. E.g. 'MECANUM_SPEED', 'GPIO_NUM_4', 'loop()'
        limit:   Max results to return (default 20)
    """
    tracer = get_tracer()
    try:
        result = tracer.keyword_search(keyword, limit=limit)
        return json.dumps(result, indent=2)
    finally:
        tracer.close()


@mcp.tool()
def project_overview(project: str = None) -> str:
    """
    Get a high-level overview of the indexed project.
    Returns file counts, symbol counts, dependency stats, and file type breakdown.
    Call this first when starting work on a project to understand its structure.

    Args:
        project: Project name filter (optional). Leave blank for all indexed files.
    """
    tracer = get_tracer()
    try:
        result = tracer.project_overview(project)
        return json.dumps(result, indent=2)
    finally:
        tracer.close()


@mcp.tool()
def index_project(path: str, project_name: str = None, force: bool = False) -> str:
    """
    Index or re-index a project directory. Run this after making significant changes
    to your codebase to keep Mnemotech's memory up to date.
    Incremental by default — only re-indexes changed files.

    Args:
        path:         Absolute or relative path to the project root directory
        project_name: Optional label for this project (defaults to folder name)
        force:        If true, re-index everything even if files haven't changed
    """
    indexer = Indexer(db_path=DB_PATH, chroma_path=CHROMA_PATH)
    try:
        stats = indexer.index_project(path, project_name=project_name,
                                      force=force, verbose=False)
        return json.dumps({
            "status": "success",
            "project": project_name or Path(path).name,
            "path": str(Path(path).resolve()),
            **stats
        }, indent=2)
    except Exception as e:
        return json.dumps({"status": "error", "message": str(e)})
    finally:
        indexer.close()


@mcp.tool()
def get_file_symbols(file_name: str) -> str:
    """
    List all symbols (functions, classes, defines, variables) defined in a specific file.
    Useful for understanding what a file exports before reading its full content.

    Args:
        file_name: File path or just the filename. E.g. 'MotorControl.cpp'
    """
    tracer = get_tracer()
    try:
        row = tracer._resolve_file(file_name)
        if not row:
            return json.dumps({"error": f"File not indexed: {file_name}"})
        symbols = tracer.store.sql.get_symbols_for_file(row["id"])
        return json.dumps({
            "file": row["path"],
            "symbols": symbols,
            "count": len(symbols)
        }, indent=2)
    finally:
        tracer.close()


# ─── Unified QMD + Code Tools ─────────────────────────────────────────────────

@mcp.tool()
def unified_search(query: str, n_code: int = 5, n_memory: int = 4) -> str:
    """
    BEST FIRST CALL. Searches BOTH codebase memory (Mnemotech) AND
    conversational memory (QMD) simultaneously. Returns merged ranked results
    with surgical pointers, relevant code files/symbols, and past sessions.

    Use this instead of semantic_search when you want full context —
    code structure + history of decisions around it.

    Args:
        query:    Natural language query. E.g. 'mecanum wheel strafing logic'
        n_code:   Max code results to return (default 5)
        n_memory: Max QMD memory results to return (default 4)
    """
    engine = get_unified()
    try:
        result = engine.search(query, n_code=n_code, n_memory=n_memory)
        return json.dumps(result, indent=2)
    finally:
        engine.close()


@mcp.tool()
def code_and_context(symbol_or_file: str, project: str = None) -> str:
    """
    Power tool: returns the full dependency chain for a symbol/file PLUS
    all related QMD memories (past debug sessions, decisions, lessons) in one call.

    Use when you're about to make a change and need BOTH:
      - What code will break (dependency chain)
      - What was decided or fixed here before (memory recall)

    Args:
        symbol_or_file: Symbol name or filename. E.g. 'MECANUM_SPEED' or 'MotorControl.cpp'
        project:        Optional project name filter
    """
    engine = get_unified()
    try:
        result = engine.code_and_context(symbol_or_file, project=project)
        return json.dumps(result, indent=2)
    finally:
        engine.close()


@mcp.tool()
def save_to_memory(memory_type: str, title: str, content: str,
                    project: str = None) -> str:
    """
    Save any finding, decision, debug session, or lesson to QMD long-term memory.
    This persists across sessions so future agents can recall it.

    memory_type options:
      - "debug"     → debugging session (problem + fix)
      - "decision"  → agent decision with rationale
      - "lesson"    → lesson learned (do/don't)
      - "overview"  → project snapshot

    For structured saves, use the specific helpers below instead.
    This tool accepts free-form markdown content.

    Args:
        memory_type: One of: debug, decision, lesson, overview
        title:       Short descriptive title
        content:     Markdown-formatted content to save
        project:     Optional project name for tagging
    """
    engine = get_unified()
    try:
        path = engine.bridge.write_memory(
            memory_type=memory_type,
            title=title,
            content=content,
            tags=[project] if project else [],
            metadata={"project": project or ""}
        )
        return json.dumps({"saved": True, "path": path}, indent=2)
    finally:
        engine.close()


@mcp.tool()
def save_debug_session(problem: str, root_cause: str, fix_applied: str,
                        files_changed: list, symbols_involved: list = None,
                        project: str = None) -> str:
    """
    Save a structured debugging session to QMD memory.
    Call this AFTER resolving a bug so future agents can learn from it.

    Args:
        problem:          What went wrong. E.g. 'MECANUM_SPEED caused motor stall'
        root_cause:       Why it happened
        fix_applied:      What was changed to fix it
        files_changed:    List of files modified. E.g. ['MotorControl.cpp']
        symbols_involved: List of symbols involved. E.g. ['MECANUM_SPEED', 'wheel_drive']
        project:          Project name. E.g. 'koda'
    """
    engine = get_unified()
    try:
        result = engine.save_debug_session(
            problem=problem, root_cause=root_cause,
            fix_applied=fix_applied, files_changed=files_changed,
            symbols_involved=symbols_involved, project=project
        )
        return json.dumps(result, indent=2)
    finally:
        engine.close()


@mcp.tool()
def save_agent_decision(decision: str, rationale: str,
                         alternatives: list = None,
                         outcome: str = None, lesson: str = None,
                         project: str = None) -> str:
    """
    Save an agent decision with rationale and lesson to QMD memory.
    Use when you've chosen a technical approach so future agents know why.

    Args:
        decision:     What was decided. E.g. 'Use ChromaDB instead of FAISS'
        rationale:    Why this was chosen
        alternatives: Other options that were considered
        outcome:      What happened as a result (optional, fill in later)
        lesson:       Key lesson for future agents
        project:      Project name
    """
    engine = get_unified()
    try:
        result = engine.save_decision(
            decision=decision, rationale=rationale,
            alternatives=alternatives, outcome=outcome,
            lesson=lesson, project=project
        )
        return json.dumps(result, indent=2)
    finally:
        engine.close()


@mcp.tool()
def recall_decisions(query: str, memory_type: str = None, n: int = 6) -> str:
    """
    Search ONLY QMD conversational memory — past debugging sessions,
    agent decisions, lessons learned, and project overviews.

    Use when you want history and context, not code search.
    E.g. 'what did we decide about the motor control approach?'

    Args:
        query:       What you're trying to recall
        memory_type: Optional filter: 'debug', 'decision', 'lesson', 'overview'
        n:           Max results (default 6)
    """
    engine = get_unified()
    try:
        results = engine.recall(query, memory_type=memory_type, n=n)
        return json.dumps({
            "query":   query,
            "filter":  memory_type,
            "results": results,
            "count":   len(results)
        }, indent=2)
    finally:
        engine.close()


@mcp.tool()
def save_chain_to_memory(symbol: str, project: str = None) -> str:
    """
    Run full_chain() on a symbol AND automatically save the result to QMD memory.
    Useful after analysing a complex dependency to preserve it for future sessions.

    Args:
        symbol:  Symbol name. E.g. 'MECANUM_SPEED'
        project: Project name for tagging
    """
    engine = get_unified()
    try:
        result = engine.save_chain_to_memory(symbol, project=project)
        return json.dumps(result, indent=2)
    finally:
        engine.close()


@mcp.tool()
def snapshot_project(project: str = None, notes: str = None) -> str:
    """
    Take a full project overview snapshot and save it to QMD memory.
    Good to run at the start/end of a work session as a progress marker.

    Args:
        project: Project name filter
        notes:   Any notes to attach to this snapshot
    """
    engine = get_unified()
    try:
        result = engine.save_overview_to_memory(project=project, notes=notes)
        return json.dumps(result, indent=2)
    finally:
        engine.close()


# ─── Entry Point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Mnemotech MCP Server")
    ap.add_argument("--transport", choices=["stdio", "sse"], default="stdio",
                    help="Transport mode. Use 'stdio' for Antigravity (default).")
    ap.add_argument("--port", type=int, default=8765,
                    help="Port for SSE transport (default: 8765)")
    ap.add_argument("--db",       default=DEFAULT_DB_PATH,  help="SQLite DB path")
    ap.add_argument("--chroma",   default=DEFAULT_CHROMA_PATH, help="ChromaDB path")
    ap.add_argument("--openclaw", default=None, help="OpenClaw base path (default: ~/.openclaw/agents)")
    ap.add_argument("--agent-id", default=None, help="Specific OpenClaw agent ID")
    args = ap.parse_args()

    DB_PATH       = args.db
    CHROMA_PATH   = args.chroma
    OPENCLAW_BASE = args.openclaw or OPENCLAW_BASE
    QMD_AGENT_ID  = args.agent_id or QMD_AGENT_ID

    if args.transport == "sse":
        print(f"🧠 Mnemotech MCP Server starting on SSE port {args.port}...",
              file=sys.stderr)
        mcp.run(transport="sse", port=args.port)
    else:
        # stdio is what Antigravity expects
        mcp.run(transport="stdio")
