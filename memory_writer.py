"""
memory_writer.py — Mnemotech Memory Writer
Converts Mnemotech results (traces, overviews, search results) into
structured markdown documents for QMD long-term memory.
Handles all four auto-write types:
  - debugging sessions
  - dependency chain results
  - agent decisions & lessons learned
  - project overviews & summaries
"""

from datetime import datetime
from pathlib import Path
from typing import Optional

from qmd_bridge import QMDBridge


class MemoryWriter:
    def __init__(self, bridge: QMDBridge = None):
        self.bridge = bridge or QMDBridge()

    # ── Debugging Sessions ────────────────────────────────────────────────────

    def save_debug_session(self,
                            problem: str,
                            root_cause: str,
                            fix_applied: str,
                            files_changed: list[str],
                            symbols_involved: list[str] = None,
                            project: str = None,
                            agent_id: str = None) -> str:
        """
        Save a debugging session to QMD memory.
        Called automatically when an agent resolves a bug.
        """
        title   = f"Debug: {problem[:60]}"
        symbols = symbols_involved or []
        files   = files_changed or []

        content = f"""## Problem
{problem}

## Root Cause
{root_cause}

## Fix Applied
{fix_applied}

## Files Changed
{chr(10).join(f'- `{f}`' for f in files) or '_None recorded_'}

## Symbols Involved
{chr(10).join(f'- `{s}`' for s in symbols) or '_None recorded_'}

## Session Metadata
- **Date:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}
- **Project:** {project or 'unknown'}
- **Resolved:** Yes
"""
        tags = ["debug", "bug-fix"] + [Path(f).stem for f in files[:5]]
        if project:
            tags.append(project)

        return self.bridge.write_memory(
            memory_type="debugging-session",
            title=title,
            content=content,
            tags=tags,
            agent_id=agent_id,
            metadata={"project": project or "", "files_changed": len(files)}
        )

    # ── Dependency Chain Results ──────────────────────────────────────────────

    def save_dependency_chain(self,
                               chain_result: dict,
                               project: str = None,
                               agent_id: str = None) -> str:
        """
        Save a dependency chain analysis result to QMD memory.
        Input is the dict returned by tracer.get_full_chain().
        """
        symbol   = chain_result.get("symbol", "unknown")
        defined  = chain_result.get("defined_in", "")
        kind     = chain_result.get("kind", "symbol")
        summary  = chain_result.get("summary", "")
        upstream = chain_result.get("upstream", {})
        downstream = chain_result.get("downstream", {})

        title = f"Dependency Chain: {symbol}"

        up_deps  = upstream.get("dependencies", [])
        down_imp = downstream.get("impacted", [])

        up_lines = "\n".join(
            f"- `{d['raw_include']}` → `{Path(d['resolved_path']).name if d.get('resolved_path') else 'unresolved'}` (depth {d['depth']})"
            for d in up_deps[:20]
        ) or "_No upstream dependencies_"

        down_lines = "\n".join(
            f"- `{Path(d['path']).name}` (depth {d['depth']})"
            for d in down_imp[:20]
        ) or "_No downstream impact_"

        content = f"""## Symbol
`{symbol}` — {kind} defined in `{Path(defined).name if defined else 'unknown'}`

## Summary
{summary}

## Upstream Dependencies ({upstream.get('count', 0)} total)
{up_lines}

## Downstream Impact ({downstream.get('count', 0)} files affected)
{down_lines}

## Analysis Metadata
- **Date:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}
- **Project:** {project or 'unknown'}
- **Source File:** `{defined}`
"""
        tags = ["dependency-chain", symbol, kind]
        if project:
            tags.append(project)

        return self.bridge.write_memory(
            memory_type="dependency-chain",
            title=title,
            content=content,
            tags=tags,
            agent_id=agent_id,
            metadata={
                "symbol":         symbol,
                "upstream_count": upstream.get("count", 0),
                "downstream_count": downstream.get("count", 0),
                "project":        project or ""
            }
        )

    # ── Agent Decisions & Lessons Learned ─────────────────────────────────────

    def save_decision(self,
                       decision: str,
                       rationale: str,
                       alternatives_considered: list[str] = None,
                       outcome: str = None,
                       lesson: str = None,
                       project: str = None,
                       agent_id: str = None) -> str:
        """
        Save an agent decision or lesson learned to QMD memory.
        """
        title = f"Decision: {decision[:60]}"
        alts  = alternatives_considered or []

        content = f"""## Decision
{decision}

## Rationale
{rationale}

## Alternatives Considered
{chr(10).join(f'- {a}' for a in alts) or '_None recorded_'}

## Outcome
{outcome or '_Pending_'}

## Lesson Learned
{lesson or '_None recorded yet_'}

## Decision Metadata
- **Date:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}
- **Project:** {project or 'unknown'}
- **Agent:** Mnemotech
"""
        tags = ["decision", "agent-decision"]
        if project:
            tags.append(project)
        if lesson:
            tags.append("lesson-learned")

        return self.bridge.write_memory(
            memory_type="agent-decision",
            title=title,
            content=content,
            tags=tags,
            agent_id=agent_id,
            metadata={"project": project or "", "has_lesson": bool(lesson)}
        )

    def save_lesson(self,
                     lesson: str,
                     context: str,
                     do_this: str = None,
                     not_this: str = None,
                     project: str = None,
                     agent_id: str = None) -> str:
        """
        Save a standalone lesson learned. Simpler form than a full decision.
        """
        title = f"Lesson: {lesson[:60]}"

        content = f"""## Lesson
{lesson}

## Context
{context}

## Do This
{do_this or '_Not specified_'}

## Not This
{not_this or '_Not specified_'}

## Metadata
- **Date:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}
- **Project:** {project or 'unknown'}
"""
        tags = ["lesson-learned"]
        if project:
            tags.append(project)

        return self.bridge.write_memory(
            memory_type="lesson-learned",
            title=title,
            content=content,
            tags=tags,
            agent_id=agent_id,
            metadata={"project": project or ""}
        )

    # ── Project Overviews & Summaries ─────────────────────────────────────────

    def save_project_overview(self,
                               overview_result: dict,
                               project: str = None,
                               notes: str = None,
                               agent_id: str = None) -> str:
        """
        Save a project overview snapshot to QMD memory.
        Input is the dict returned by tracer.project_overview().
        """
        project  = project or overview_result.get("project", "unknown")
        title    = f"Project Overview: {project} ({datetime.utcnow().strftime('%Y-%m-%d')})"
        exts     = overview_result.get("by_extension", {})

        ext_lines = "\n".join(
            f"| `{ext}` | {count} |"
            for ext, count in sorted(exts.items(), key=lambda x: -x[1])
        ) or "_No data_"

        content = f"""## Project: {project}

## Stats Snapshot
| Metric | Value |
|--------|-------|
| Files indexed | {overview_result.get('file_count', 0)} |
| Total lines | {overview_result.get('total_lines', 0):,} |
| Symbols | {overview_result.get('symbols', 0):,} |
| Dependencies | {overview_result.get('dependencies', 0)} |
| Resolved deps | {overview_result.get('resolved_deps', 0)} |

## File Types
| Extension | Count |
|-----------|-------|
{ext_lines}

## Notes
{notes or '_No additional notes_'}

## Snapshot Metadata
- **Date:** {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}
- **Captured by:** Mnemotech
"""
        tags = ["project-overview", "snapshot", project]

        return self.bridge.write_memory(
            memory_type="project-overview",
            title=title,
            content=content,
            tags=tags,
            agent_id=agent_id,
            metadata={
                "project":    project,
                "file_count": overview_result.get("file_count", 0),
                "total_lines": overview_result.get("total_lines", 0)
            }
        )

    # ── Batch Auto-Write ──────────────────────────────────────────────────────

    def auto_save_chain_result(self, chain_result: dict,
                                project: str = None,
                                agent_id: str = None) -> dict:
        """
        Convenience: after a full_chain() call, auto-save to QMD.
        Returns the written file path.
        """
        if "error" in chain_result:
            return {"saved": False, "reason": chain_result["error"]}

        path = self.save_dependency_chain(chain_result, project=project,
                                           agent_id=agent_id)
        return {"saved": True, "path": path}

    def auto_save_overview(self, overview_result: dict,
                            project: str = None,
                            notes: str = None,
                            agent_id: str = None) -> dict:
        """
        Convenience: after a project_overview() call, auto-save to QMD.
        """
        path = self.save_project_overview(overview_result, project=project,
                                           notes=notes, agent_id=agent_id)
        return {"saved": True, "path": path}


if __name__ == "__main__":
    import json

    writer = MemoryWriter()

    # Test debug session write
    path = writer.save_debug_session(
        problem="MECANUM_SPEED value too high caused motor stall on ESP32-S3",
        root_cause="MotorControl.cpp uses MECANUM_SPEED directly without clamping",
        fix_applied="Added clamp(MECANUM_SPEED, 0, 200) in wheel_drive() function",
        files_changed=["MotorControl.cpp", "Esp32Config.h"],
        symbols_involved=["MECANUM_SPEED", "wheel_drive", "clamp"],
        project="koda"
    )
    print(f"✓ Debug session saved: {path}")
