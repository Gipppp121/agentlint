"""Auto-discovery for AI coding agent instruction files and Agent Skills."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

IGNORED_DIRS = frozenset(
    {
        ".git",
        ".hg",
        ".svn",
        "node_modules",
        ".venv",
        "venv",
        "__pycache__",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
        "target",
        ".next",
        ".nuxt",
        "coverage",
    }
)

EXACT_INSTRUCTION_NAMES: dict[str, str] = {
    "AGENTS.md": "agents",
    "AGENTS.override.md": "agents",
    "CLAUDE.md": "claude",
    "CLAUDE.local.md": "claude",
    "CODEX.md": "codex",
    "GEMINI.md": "gemini",
    ".cursorrules": "cursor",
    ".windsurfrules": "windsurf",
    ".clinerules": "cline",
}


@dataclass(frozen=True)
class DiscoveredFile:
    abs_path: Path
    rel_path: str
    kind: str  # agents | claude | cursor | copilot | skill | codex | gemini | windsurf | cline


def discover_instruction_files(root: Path) -> list[DiscoveredFile]:
    """Walk `root` and return all recognized agent instruction and skill files."""
    root = root.resolve()
    found: list[DiscoveredFile] = []
    seen: set[Path] = set()

    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        rel_dir = current.relative_to(root)

        # Prune ignored directories while keeping .github, .cursor, .claude, .agents
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in IGNORED_DIRS
            and (not d.startswith(".") or d in {".github", ".cursor", ".claude", ".agents", ".codex"})
        )

        for fname in sorted(filenames):
            fpath = current / fname
            if fpath in seen:
                continue
            rel_posix = fpath.relative_to(root).as_posix()

            kind: str | None = None
            if fname in EXACT_INSTRUCTION_NAMES:
                kind = EXACT_INSTRUCTION_NAMES[fname]
            elif fname == "SKILL.md":
                kind = "skill"
            elif rel_posix == ".github/copilot-instructions.md" or (
                rel_posix.startswith(".github/instructions/") and fname.endswith(".instructions.md")
            ):
                kind = "copilot"
            elif rel_posix.startswith(".cursor/rules/") and fname.endswith((".mdc", ".md")):
                kind = "cursor"
            elif rel_posix.startswith(".claude/rules/") and fname.endswith(".md"):
                kind = "claude"

            if kind is not None:
                seen.add(fpath)
                found.append(DiscoveredFile(abs_path=fpath, rel_path=rel_posix, kind=kind))

    return sorted(found, key=lambda d: d.rel_path)
