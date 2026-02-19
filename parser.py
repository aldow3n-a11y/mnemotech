"""
parser.py — Mnemotech File Parser
Extracts symbols, includes, and functions from .ino/.cpp/.h files.
"""

import re
import os
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional


SUPPORTED_EXTENSIONS = {".ino", ".cpp", ".h", ".hpp", ".c"}

# Regex patterns
RE_INCLUDE       = re.compile(r'#include\s+[<"]([^>"]+)[>"]')
RE_DEFINE        = re.compile(r'#define\s+(\w+)\s+(.*)')
RE_FUNCTION_DEF  = re.compile(
    r'(?:(?:static|inline|virtual|explicit|extern)\s+)*'
    r'(?:[\w:<>\*&]+\s+)+(\w+)\s*\(([^)]*)\)\s*(?:const\s*)?(?:override\s*)?[{;]'
)
RE_CLASS_DEF     = re.compile(r'\bclass\s+(\w+)')
RE_STRUCT_DEF    = re.compile(r'\bstruct\s+(\w+)')
RE_GLOBAL_VAR    = re.compile(r'^(?:const\s+|static\s+|volatile\s+)*[\w:<>\*&]+\s+(\w+)\s*[=;]', re.MULTILINE)
RE_COMMENT_BLOCK = re.compile(r'/\*.*?\*/', re.DOTALL)
RE_COMMENT_LINE  = re.compile(r'//[^\n]*')


@dataclass
class ParsedFile:
    path: str
    extension: str
    includes: list[str]         = field(default_factory=list)
    defines: dict[str, str]     = field(default_factory=dict)
    functions: list[dict]       = field(default_factory=list)
    classes: list[str]          = field(default_factory=list)
    structs: list[str]          = field(default_factory=list)
    global_vars: list[str]      = field(default_factory=list)
    raw_content: str            = ""
    line_count: int             = 0
    error: Optional[str]        = None


def strip_comments(source: str) -> str:
    source = RE_COMMENT_BLOCK.sub(" ", source)
    source = RE_COMMENT_LINE.sub("", source)
    return source


def parse_file(filepath: str | Path) -> ParsedFile:
    """Parse a single .ino/.cpp/.h file and return a ParsedFile object."""
    filepath = Path(filepath)
    result = ParsedFile(
        path=str(filepath.resolve()),
        extension=filepath.suffix.lower()
    )

    try:
        raw = filepath.read_text(encoding="utf-8", errors="replace")
        result.raw_content = raw
        result.line_count = raw.count("\n") + 1

        # Includes — search raw (includes use preprocessor so keep them)
        result.includes = RE_INCLUDE.findall(raw)

        # Strip comments before extracting symbols
        clean = strip_comments(raw)

        # Defines
        for match in RE_DEFINE.finditer(raw):
            result.defines[match.group(1)] = match.group(2).strip()

        # Functions
        seen_funcs = set()
        for match in RE_FUNCTION_DEF.finditer(clean):
            name = match.group(1)
            params = match.group(2).strip()
            # Filter out control flow keywords and common false positives
            if name in {"if", "for", "while", "switch", "return", "else"}:
                continue
            if name not in seen_funcs:
                seen_funcs.add(name)
                # Find the approximate line number
                line_no = raw[:match.start()].count("\n") + 1
                result.functions.append({
                    "name": name,
                    "params": params,
                    "line": line_no
                })

        # Classes and structs
        result.classes = list(set(RE_CLASS_DEF.findall(clean)))
        result.structs = list(set(RE_STRUCT_DEF.findall(clean)))

        # Global variables (top-level only, rough heuristic)
        result.global_vars = list(set(RE_GLOBAL_VAR.findall(clean)))

    except Exception as e:
        result.error = str(e)

    return result


def parse_project(root_dir: str | Path, verbose: bool = False) -> list[ParsedFile]:
    """Walk a project directory and parse all supported source files."""
    root_dir = Path(root_dir)
    results = []

    for path in sorted(root_dir.rglob("*")):
        if path.suffix.lower() not in SUPPORTED_EXTENSIONS:
            continue
        # Skip common build/cache directories
        if any(part in path.parts for part in {
            "build", ".pio", ".git", "node_modules", "__pycache__", ".cache"
        }):
            continue
        if verbose:
            print(f"  Parsing: {path.relative_to(root_dir)}")
        results.append(parse_file(path))

    return results


if __name__ == "__main__":
    import sys
    import json

    target = sys.argv[1] if len(sys.argv) > 1 else "."
    files = parse_project(target, verbose=True)
    print(f"\nParsed {len(files)} files.")
    for f in files[:3]:
        print(json.dumps({
            "path": f.path,
            "includes": f.includes,
            "functions": [fn["name"] for fn in f.functions],
            "defines": list(f.defines.keys())
        }, indent=2))
