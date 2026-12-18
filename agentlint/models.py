"""Core data structures for agentlint reports and diagnostics."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"

    @property
    def penalty(self) -> int:
        return {
            Severity.ERROR: 12,
            Severity.WARNING: 5,
            Severity.INFO: 2,
        }[self]


@dataclass(frozen=True)
class RuleMeta:
    code: str
    name: str
    category: str
    default_severity: Severity
    summary: str
    fixable: bool = False


@dataclass
class Finding:
    rule: str
    severity: Severity
    category: str
    file: str
    line: int
    message: str
    suggestion: str = ""
    excerpt: str = ""
    fixable: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["severity"] = self.severity.value
        return data


@dataclass
class FileReport:
    path: str
    kind: str
    lines: int
    words: int
    chars: int
    tokens: int
    findings: list[Finding] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "kind": self.kind,
            "lines": self.lines,
            "words": self.words,
            "chars": self.chars,
            "tokens": self.tokens,
            "findings": [f.to_dict() for f in self.findings],
        }


@dataclass
class CostEstimate:
    model: str
    input_per_million_usd: float
    cached_per_million_usd: float
    per_1k_turns_uncached_usd: float
    per_1k_turns_cached_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class AuditReport:
    root: str
    files: list[FileReport]
    cross_file_findings: list[Finding]
    total_tokens: int
    total_lines: int
    score: int
    grade: str
    budget_file_limit: int
    budget_total_limit: int
    cost_estimates: list[CostEstimate]

    @property
    def all_findings(self) -> list[Finding]:
        out: list[Finding] = []
        for fr in self.files:
            out.extend(fr.findings)
        out.extend(self.cross_file_findings)
        severity_order = {Severity.ERROR: 0, Severity.WARNING: 1, Severity.INFO: 2}
        return sorted(out, key=lambda f: (severity_order[f.severity], f.file, f.line, f.rule))

    @property
    def error_count(self) -> int:
        return sum(1 for f in self.all_findings if f.severity == Severity.ERROR)

    @property
    def warning_count(self) -> int:
        return sum(1 for f in self.all_findings if f.severity == Severity.WARNING)

    @property
    def info_count(self) -> int:
        return sum(1 for f in self.all_findings if f.severity == Severity.INFO)

    def to_dict(self) -> dict[str, Any]:
        return {
            "root": self.root,
            "score": self.score,
            "grade": self.grade,
            "total_files": len(self.files),
            "total_lines": self.total_lines,
            "total_tokens": self.total_tokens,
            "budget": {
                "file_limit": self.budget_file_limit,
                "total_limit": self.budget_total_limit,
            },
            "counts": {
                "errors": self.error_count,
                "warnings": self.warning_count,
                "info": self.info_count,
            },
            "cost_estimates": [c.to_dict() for c in self.cost_estimates],
            "files": [fr.to_dict() for fr in self.files],
            "cross_file_findings": [f.to_dict() for f in self.cross_file_findings],
        }
