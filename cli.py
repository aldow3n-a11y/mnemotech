"""
cli.py — Mnemotech Command Line Interface
Run Mnemotech directly from the terminal without an MCP client.
"""

import sys
import json
import argparse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from indexer import Indexer
from tracer import DependencyTracer
from storage import DEFAULT_DB_PATH, DEFAULT_CHROMA_PATH


def print_json(data: dict):
    print(json.dumps(data, indent=2))


def cmd_index(args):
    indexer = Indexer(db_path=args.db, chroma_path=args.chroma)
    indexer.index_project(
        args.path,
        project_name=args.name,
        force=args.force,
        verbose=True
    )
    indexer.close()


def cmd_chain(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    print_json(t.get_full_chain(args.symbol))
    t.close()


def cmd_impact(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    print_json(t.get_impact_chain(args.file))
    t.close()


def cmd_deps(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    print_json(t.get_dependency_chain(args.file))
    t.close()


def cmd_search(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    print_json(t.semantic_search(args.query))
    t.close()


def cmd_keyword(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    results = t.keyword_search(args.term, limit=args.limit)
    print_json(results)
    t.close()


def cmd_pointers(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    print_json(t.get_pointers(args.query))
    t.close()


def cmd_overview(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    print_json(t.project_overview(args.project))
    t.close()


def cmd_symbols(args):
    t = DependencyTracer(db_path=args.db, chroma_path=args.chroma)
    row = t._resolve_file(args.file)
    if not row:
        print(json.dumps({"error": f"File not found: {args.file}"}))
    else:
        syms = t.store.sql.get_symbols_for_file(row["id"])
        print_json({"file": row["path"], "symbols": syms})
    t.close()


def main():
    ap = argparse.ArgumentParser(
        prog="mnemotech",
        description="🧠 Mnemotech — Surgical Codebase Memory System"
    )
    ap.add_argument("--db",     default=DEFAULT_DB_PATH,     help="SQLite DB path")
    ap.add_argument("--chroma", default=DEFAULT_CHROMA_PATH, help="ChromaDB path")

    sub = ap.add_subparsers(dest="command", required=True)

    # index
    p = sub.add_parser("index", help="Index a project directory")
    p.add_argument("path",   nargs="?", default=".", help="Project root (default: .)")
    p.add_argument("--name", help="Project name")
    p.add_argument("--force", action="store_true", help="Force full re-index")
    p.set_defaults(func=cmd_index)

    # chain
    p = sub.add_parser("chain", help="Full dependency chain for a symbol")
    p.add_argument("symbol", help="Symbol name e.g. MECANUM_SPEED")
    p.set_defaults(func=cmd_chain)

    # impact
    p = sub.add_parser("impact", help="What breaks if I change this file?")
    p.add_argument("file", help="Filename or path e.g. Esp32Config.h")
    p.set_defaults(func=cmd_impact)

    # deps
    p = sub.add_parser("deps", help="What does this file depend on?")
    p.add_argument("file", help="Filename or path")
    p.set_defaults(func=cmd_deps)

    # search
    p = sub.add_parser("search", help="Semantic natural-language search")
    p.add_argument("query", help="e.g. 'how does the robot handle movement'")
    p.set_defaults(func=cmd_search)

    # keyword
    p = sub.add_parser("keyword", help="Exact keyword search (FTS5)")
    p.add_argument("term",  help="Exact term e.g. GPIO_NUM_4")
    p.add_argument("--limit", type=int, default=20)
    p.set_defaults(func=cmd_keyword)

    # pointers
    p = sub.add_parser("pointers", help="Get surgical pointers for a query")
    p.add_argument("query", help="Natural language query")
    p.set_defaults(func=cmd_pointers)

    # overview
    p = sub.add_parser("overview", help="Project stats overview")
    p.add_argument("--project", default=None, help="Filter by project name")
    p.set_defaults(func=cmd_overview)

    # symbols
    p = sub.add_parser("symbols", help="List all symbols in a file")
    p.add_argument("file", help="Filename or path")
    p.set_defaults(func=cmd_symbols)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
