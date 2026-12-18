"""agentlint: Static analyzer, token-budget profiler, and auto-fixer for agent instruction files."""

from .analyzer import analyze_repo
from .fixer import fix_repo
from .models import AuditReport, FileReport, Finding, RuleMeta, Severity
from .rules import RULE_REGISTRY

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "AuditReport",
    "FileReport",
    "Finding",
    "RuleMeta",
    "Severity",
    "RULE_REGISTRY",
    "analyze_repo",
    "fix_repo",
]
