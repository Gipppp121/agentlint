"""Safe, deterministic auto-fixer for agent instruction files."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path

from .discovery import discover_instruction_files
from .rules import is_filler_bullet, normalize_bullet
from .tokenizer import estimate_tokens

_BULLET_RE = re.compile(r"^\s*(?:[-*+]|\d+\.)\s+(.+)$")
_CODE_FENCE_RE = re.compile(r"^\s*(?:```|~~~)")


@dataclass
class FileFixResult:
    rel_path: str
    tokens_before: int
    tokens_after: int
    removed_duplicates: int
    removed_filler: int
    diff: str
    applied: bool

    @property
    def tokens_saved(self) -> int:
        return max(0, self.tokens_before - self.tokens_after)


@dataclass
class FixSummary:
    root: str
    applied: bool
    files: list[FileFixResult] = field(default_factory=list)

    @property
    def total_tokens_before(self) -> int:
        return sum(f.tokens_before for f in self.files)

    @property
    def total_tokens_after(self) -> int:
        return sum(f.tokens_after for f in self.files)

    @property
    def total_tokens_saved(self) -> int:
        return max(0, self.total_tokens_before - self.total_tokens_after)

    @property
    def changed_files(self) -> int:
        return sum(1 for f in self.files if f.diff)


def clean_instruction_text(text: str) -> tuple[str, int, int]:
    """Strip zero-signal filler bullets, deduplicate repeated bullets, and normalize whitespace."""
    lines = text.splitlines()
    out_lines: list[str] = []
    seen_bullets: list[list[str]] = []
    removed_duplicates = 0
    removed_filler = 0
    in_fence = False

    for line in lines:
        if _CODE_FENCE_RE.match(line):
            in_fence = not in_fence
            out_lines.append(line.rstrip())
            continue

        if in_fence:
            out_lines.append(line.rstrip())
            continue

        m = _BULLET_RE.match(line)
        if m:
            body = m.group(1).strip()
            if is_filler_bullet(body):
                removed_filler += 1
                continue

            tokens = normalize_bullet(body)
            if len(tokens) >= 3:
                tok_set = set(tokens)
                is_dup = False
                for prev in seen_bullets:
                    prev_set = set(prev)
                    union = len(tok_set | prev_set)
                    jaccard = len(tok_set & prev_set) / union if union else 0.0
                    if tokens == prev or (len(tokens) >= 5 and jaccard >= 0.78):
                        is_dup = True
                        break
                if is_dup:
                    removed_duplicates += 1
                    continue
                seen_bullets.append(tokens)

        out_lines.append(line.rstrip())

    collapsed: list[str] = []
    blank_run = 0
    for line in out_lines:
        if not line.strip():
            blank_run += 1
            if blank_run <= 1:
                collapsed.append("")
        else:
            blank_run = 0
            collapsed.append(line)

    cleaned = "\n".join(collapsed).strip() + "\n" if collapsed else ""
    return cleaned, removed_duplicates, removed_filler


def fix_repo(root: str | Path, *, apply: bool = False) -> FixSummary:
    """Preview (default) or apply safe fixes across discovered instruction files."""
    root_path = Path(root).resolve()
    discovered = discover_instruction_files(root_path)
    results: list[FileFixResult] = []

    for item in discovered:
        original = item.abs_path.read_text(encoding="utf-8", errors="replace")
        cleaned, dup_count, filler_count = clean_instruction_text(original)
        tokens_before = estimate_tokens(original)
        tokens_after = estimate_tokens(cleaned)

        diff_lines = list(
            difflib.unified_diff(
                original.splitlines(keepends=True),
                cleaned.splitlines(keepends=True),
                fromfile=f"a/{item.rel_path}",
                tofile=f"b/{item.rel_path}",
            )
        )
        diff_str = "".join(diff_lines)

        if apply and diff_str:
            item.abs_path.write_text(cleaned, encoding="utf-8")

        results.append(
            FileFixResult(
                rel_path=item.rel_path,
                tokens_before=tokens_before,
                tokens_after=tokens_after,
                removed_duplicates=dup_count,
                removed_filler=filler_count,
                diff=diff_str,
                applied=bool(apply and diff_str),
            )
        )

    return FixSummary(root=str(root_path), applied=apply, files=results)
