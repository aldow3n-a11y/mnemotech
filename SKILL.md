---
name: mnemotech
description: Surgical Codebase Memory System for ESP32/Robotics Projects. Hybrid storage combining SQLite (knowledge graph) and ChromaDB (semantic search) for precise, low-token codebase awareness.
metadata:
  {
    "openclaw":
      {
        "emoji": "🧠",
        "requires":
          {
            "bins": ["python3"],
            "pip": ["chromadb", "sentence-transformers", "mcp"],
          },
      },
  }
---

# Mnemotech

Surgical Codebase Memory System for ESP32 / Robotics Projects.

## What It Does

- **Index codebases** — parses `.ino`, `.cpp`, `.h` files, extracts symbols, includes, functions
- **Semantic search** — ChromaDB vector search for natural language queries
- **Dependency tracing** — "what breaks if I change X?"
- **MCP server** — integrates with Antigravity / OpenClaw
- **QMD bridge** — connects with OpenClaw conversational memory

## Architecture

```
mnemotech/
├── parser.py           → Extracts symbols from code
├── storage.py          → SQLite KG + ChromaDB
├── indexer.py          → Walk project → feed parser
├── tracer.py           → Dependency chains
├── unified_search.py   → Code + QMD unified search
├── qmd_bridge.py       → OpenClaw memory bridge
├── memory_writer.py    → Memory writing
├── server.py           → MCP server
├── cli.py              → Terminal CLI
└── setup.sh / setup_qmd.sh
```

## Installation

```bash
# Install dependencies
pip install -r requirements.txt

# Or use setup script
chmod +x setup.sh && ./setup.sh
```

## Requirements

```
chromadb>=0.5.0
sentence-transformers>=3.0.0
mcp[fastmcp]>=1.0.0
```

## CLI Commands

| Command | Example |
|---------|---------|
| `index <path>` | `./mnemotech index ~/koda --name koda` |
| `chain <symbol>` | `./mnemotech chain MECANUM_SPEED` |
| `impact <file>` | `./mnemotech impact Esp32Config.h` |
| `search <query>` | `./mnemotech search "strafe logic"` |
| `keyword <term>` | `./mnemotech keyword GPIO_NUM_4` |

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `MNEMOTECH_DB` | `./mnemotech.db` | SQLite database path |
| `MNEMOTECH_CHROMA` | `./mnemotech_chroma` | ChromaDB storage path |
| `MNEMOTECH_EMBED_MODEL` | `all-MiniLM-L6-v2` | Embedding model |

## Use Cases

- **ESP32 robotics projects** — track motor controls, sensor logic, dependencies
- **Codebase awareness** — give agents precise context about your code
- **Impact analysis** — know what breaks before you refactor
- **Semantic search** — ask "how does X work" and get relevant code

## GitHub

https://github.com/aldow3n-a11y/mnemotech
