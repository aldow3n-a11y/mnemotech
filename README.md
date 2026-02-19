# 🧠 Mnemotech
### Surgical Codebase Memory System for ESP32 / Robotics Projects

Hybrid storage engine combining **SQLite** (structured relationships) 
and **ChromaDB** (semantic search) to give AI agents precise, low-token codebase awareness.

---

## Architecture

```
mnemotech/
├── parser.py    → Extracts symbols, includes, functions from .ino/.cpp/.h
├── storage.py   → SQLite knowledge graph + ChromaDB vector store
├── indexer.py   → Walks your project and feeds the parser into storage
├── tracer.py    → Dependency chain queries ("what breaks if I change X?")
├── server.py    → MCP server for Antigravity integration
└── cli.py       → Direct terminal usage
```

---

## Quick Start (Linux)

```bash
chmod +x setup.sh && ./setup.sh
./mnemotech index /path/to/koda-robot --name koda
./mnemotech chain MECANUM_SPEED
./mnemotech impact Esp32Config.h
./mnemotech search "how does the robot handle movement"
```

---

## CLI Reference

| Command | Example |
|---|---|
| `index <path>` | `./mnemotech index ~/koda --name koda` |
| `chain <symbol>` | `./mnemotech chain MECANUM_SPEED` |
| `impact <file>` | `./mnemotech impact Esp32Config.h` |
| `deps <file>` | `./mnemotech deps MotorControl.cpp` |
| `search <query>` | `./mnemotech search "strafe logic"` |
| `keyword <term>` | `./mnemotech keyword GPIO_NUM_4` |
| `pointers <query>` | `./mnemotech pointers "wheel velocity"` |
| `overview` | `./mnemotech overview --project koda` |
| `symbols <file>` | `./mnemotech symbols MotorControl.cpp` |

---

## Antigravity MCP Integration

After `setup.sh`, open `antigravity_mcp.json` and paste its contents into
Antigravity → Settings → MCP Servers. Restart Antigravity.

**In agent chat:**
```
@mnemotech find the dependency chain for the mecanum wheel strafing function
@mnemotech what files will break if I change Esp32Config.h
@mnemotech search: how does the robot handle movement
```

---

## Environment Variables

| Variable | Default | Description |
|---|---|---|
| `MNEMOTECH_DB` | `./mnemotech.db` | SQLite database path |
| `MNEMOTECH_CHROMA` | `./mnemotech_chroma` | ChromaDB storage path |
| `MNEMOTECH_EMBED_MODEL` | `all-MiniLM-L6-v2` | Embedding model |
