"""
qmd_bridge.py — Mnemotech QMD Bridge
Wraps the QMD CLI so Python can read from and write to OpenClaw's
markdown memory collections. Works with the default OpenClaw path:
~/.openclaw/agents/<id>/qmd/
"""

import os
import json
import subprocess
import shutil
from pathlib import Path
from datetime import datetime
from typing import Optional


# ─── Configuration ────────────────────────────────────────────────────────────

DEFAULT_OPENCLAW_BASE = Path.home() / ".openclaw" / "agents"
QMD_COLLECTION_NAME   = os.environ.get("QMD_COLLECTION", "mnemotech")

# QMD is a Bun-based CLI tool
BUN_PATH = os.environ.get("BUN_PATH", shutil.which("bun") or str(Path.home() / ".bun" / "bin" / "bun"))
QMD_PATH = os.environ.get("QMD_PATH", shutil.which("qmd") or str(Path.home() / ".bun" / "bin" / "qmd"))


# ─── QMD Document Schema ──────────────────────────────────────────────────────

MEMORY_TYPES = {
    "debug":     "debugging-session",
    "decision":  "agent-decision",
    "dependency":"dependency-chain",
    "overview":  "project-overview",
    "lesson":    "lesson-learned",
}


# ─── Bridge Class ─────────────────────────────────────────────────────────────

class QMDBridge:
    def __init__(self, openclaw_base: str = None, agent_id: str = None):
        """
        openclaw_base: path to ~/.openclaw/agents
        agent_id:      specific agent folder (if None, uses all agents)
        """
        self.base    = Path(openclaw_base or DEFAULT_OPENCLAW_BASE)
        self.agent_id = agent_id
        self._verify_qmd()

    # ── Setup & Verification ─────────────────────────────────────────────────

    def _verify_qmd(self):
        """Check if QMD is available. Warn but don't crash if not."""
        self._qmd_available = Path(QMD_PATH).exists() or shutil.which("qmd") is not None
        if not self._qmd_available:
            print(
                "⚠️  QMD not found. Run setup_qmd.sh to install it.\n"
                "   Write operations will be markdown-only until QMD is installed.",
                flush=True
            )

    def is_available(self) -> bool:
        return self._qmd_available

    # ── Collection Path Resolution ────────────────────────────────────────────

    def get_collection_paths(self) -> list[Path]:
        """
        Return all QMD collection paths across agents.
        If agent_id is set, returns only that agent's path.
        """
        if not self.base.exists():
            return []

        if self.agent_id:
            p = self.base / self.agent_id / "qmd"
            return [p] if p.exists() else []

        # Discover all agent QMD folders
        paths = []
        for agent_dir in self.base.iterdir():
            if not agent_dir.is_dir():
                continue
            qmd_dir = agent_dir / "qmd"
            if qmd_dir.exists():
                paths.append(qmd_dir)
        return paths

    def get_mnemotech_collection(self, agent_id: str = None) -> Path:
        """
        Get (or create) the mnemotech-specific collection folder for an agent.
        Defaults to the first discovered agent, or uses agent_id if provided.
        """
        aid = agent_id or self.agent_id
        if aid:
            base = self.base / aid / "qmd" / QMD_COLLECTION_NAME
        else:
            # Use first available agent
            agents = list(self.base.iterdir()) if self.base.exists() else []
            agents = [a for a in agents if a.is_dir()]
            if not agents:
                # Fallback: create local qmd folder
                base = Path(".") / "qmd_memory" / QMD_COLLECTION_NAME
            else:
                base = agents[0] / "qmd" / QMD_COLLECTION_NAME

        base.mkdir(parents=True, exist_ok=True)
        return base

    # ── Search ───────────────────────────────────────────────────────────────

    def search(self, query: str, collection_path: Path = None,
               n_results: int = 5) -> list[dict]:
        """
        Search QMD collections. Falls back to simple markdown grep if QMD not available.
        """
        if collection_path is None:
            paths = self.get_collection_paths()
        else:
            paths = [collection_path]

        if not paths:
            return []

        results = []
        for path in paths:
            if self._qmd_available:
                results.extend(self._qmd_search(query, path, n_results))
            else:
                results.extend(self._fallback_search(query, path, n_results))

        # Deduplicate and sort by score
        seen = set()
        deduped = []
        for r in results:
            key = r.get("file", "") + r.get("excerpt", "")[:50]
            if key not in seen:
                seen.add(key)
                deduped.append(r)

        return sorted(deduped, key=lambda x: x.get("score", 0), reverse=True)[:n_results]

    def _qmd_search(self, query: str, collection_path: Path,
                     n_results: int) -> list[dict]:
        """Run QMD CLI search."""
        try:
            result = subprocess.run(
                [QMD_PATH, "search", query,
                 "--path", str(collection_path),
                 "--limit", str(n_results),
                 "--format", "json"],
                capture_output=True, text=True, timeout=15
            )
            if result.returncode != 0:
                return self._fallback_search(query, collection_path, n_results)

            data = json.loads(result.stdout)
            # Normalise QMD output format
            hits = data if isinstance(data, list) else data.get("results", [])
            return [
                {
                    "source":    "qmd",
                    "file":      h.get("path", ""),
                    "title":     h.get("title", ""),
                    "excerpt":   h.get("content", "")[:400],
                    "score":     h.get("score", 0.5),
                    "tags":      h.get("tags", []),
                    "memory_type": h.get("type", "unknown"),
                    "agent_path": str(collection_path)
                }
                for h in hits
            ]
        except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
            return self._fallback_search(query, collection_path, n_results)

    def _fallback_search(self, query: str, collection_path: Path,
                          n_results: int) -> list[dict]:
        """
        Simple grep-based fallback when QMD isn't available.
        Searches markdown files for query terms.
        """
        results = []
        terms   = query.lower().split()

        for md_file in collection_path.rglob("*.md"):
            try:
                content = md_file.read_text(encoding="utf-8", errors="replace")
                lower   = content.lower()
                hits    = sum(1 for t in terms if t in lower)
                if hits == 0:
                    continue

                # Extract title from first H1 or filename
                title = md_file.stem.replace("-", " ").replace("_", " ").title()
                for line in content.split("\n"):
                    if line.startswith("# "):
                        title = line[2:].strip()
                        break

                # Extract relevant excerpt
                idx = lower.find(terms[0]) if terms else 0
                start = max(0, idx - 100)
                excerpt = content[start:start + 400].replace("\n", " ").strip()

                results.append({
                    "source":      "qmd_fallback",
                    "file":        str(md_file),
                    "title":       title,
                    "excerpt":     excerpt,
                    "score":       hits / len(terms),
                    "tags":        [],
                    "memory_type": self._infer_type(content),
                    "agent_path":  str(collection_path)
                })
            except Exception:
                continue

        return sorted(results, key=lambda x: x["score"], reverse=True)[:n_results]

    # ── Write ─────────────────────────────────────────────────────────────────

    def write_memory(self, memory_type: str, title: str, content: str,
                     tags: list[str] = None, agent_id: str = None,
                     metadata: dict = None) -> str:
        """
        Write a memory document to QMD collection.
        Returns the path of the written file.
        """
        collection = self.get_mnemotech_collection(agent_id)
        slug       = self._slugify(title)
        timestamp  = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        filename   = f"{memory_type}-{timestamp}-{slug}.md"
        filepath   = collection / filename

        tags     = tags or []
        metadata = metadata or {}

        # Build frontmatter
        fm_tags = ", ".join(f'"{t}"' for t in tags + ["mnemotech", memory_type])
        frontmatter = f"""---
title: "{title}"
type: {memory_type}
created: {datetime.utcnow().isoformat()}
tags: [{fm_tags}]
source: mnemotech
"""
        for k, v in metadata.items():
            if isinstance(v, str):
                frontmatter += f'{k}: "{v}"\n'
            else:
                frontmatter += f"{k}: {json.dumps(v)}\n"
        frontmatter += "---\n\n"

        filepath.write_text(frontmatter + content, encoding="utf-8")

        # If QMD is available, also index it
        if self._qmd_available:
            self._qmd_index(str(collection))

        return str(filepath)

    def _qmd_index(self, collection_path: str):
        """Tell QMD to re-index a collection folder."""
        try:
            subprocess.run(
                [QMD_PATH, "index", collection_path],
                capture_output=True, timeout=30
            )
        except (subprocess.TimeoutExpired, FileNotFoundError):
            pass

    # ── List Collections ──────────────────────────────────────────────────────

    def list_collections(self) -> list[dict]:
        """List all discovered QMD collections with doc counts."""
        result = []
        for path in self.get_collection_paths():
            md_files = list(path.rglob("*.md"))
            result.append({
                "path":      str(path),
                "agent":     path.parent.parent.name,
                "doc_count": len(md_files),
                "collections": [d.name for d in path.iterdir() if d.is_dir()]
            })
        return result

    # ── Utilities ─────────────────────────────────────────────────────────────

    def _slugify(self, text: str) -> str:
        import re
        text = text.lower().strip()
        text = re.sub(r'[^\w\s-]', '', text)
        text = re.sub(r'[\s_-]+', '-', text)
        return text[:40]

    def _infer_type(self, content: str) -> str:
        lower = content.lower()
        if "fixed" in lower or "bug" in lower or "debug" in lower:
            return "debugging-session"
        if "decided" in lower or "decision" in lower:
            return "agent-decision"
        if "depends on" in lower or "dependency" in lower:
            return "dependency-chain"
        if "overview" in lower or "summary" in lower:
            return "project-overview"
        return "general"


if __name__ == "__main__":
    bridge = QMDBridge()
    print("QMD available:", bridge.is_available())
    print("Collections:", json.dumps(bridge.list_collections(), indent=2))
