"""Repository analyzer and deterministic health scorer."""

from __future__ import annotations

from pathlib import Path

from .discovery import discover_instruction_files
from .models import AuditReport, FileReport, Finding
from .rules import (
    check_boundaries,
    check_budget,
    check_contradictions_in_file,
    check_cross_file_rules,
    check_dead_paths,
    check_dead_scripts,
    check_duplicates_and_filler,
    check_secrets_and_local_paths,
    check_skill_frontmatter,
    check_wall_of_text,
)
from .tokenizer import estimate_costs, estimate_tokens


def compute_score(findings: list[Finding]) -> tuple[int, str]:
    """Compute a deterministic 0-100 health score and letter grade."""
    penalty = sum(f.severity.penalty for f in findings)
    score = max(0, 100 - penalty)
    if score >= 90:
        grade = "A"
    elif score >= 80:
        grade = "B"
    elif score >= 70:
        grade = "C"
    elif score >= 55:
        grade = "D"
    else:
        grade = "F"
    return score, grade


def analyze_repo(
    root: str | Path,
    *,
    file_budget: int = 1500,
    total_budget: int = 3500,
    ignore_rules: set[str] | None = None,
) -> AuditReport:
    """Discover and analyze all agent instruction files in root."""
    root_path = Path(root).resolve()
    ignored = {r.upper() for r in (ignore_rules or set())}

    discovered = discover_instruction_files(root_path)
    file_reports: list[FileReport] = []
    file_texts: dict[str, tuple[str, str]] = {}

    total_tokens = 0
    total_lines = 0

    for item in discovered:
        text = item.abs_path.read_text(encoding="utf-8", errors="replace")
        lines = text.splitlines()
        tokens = estimate_tokens(text)
        words = len(text.split())

        total_tokens += tokens
        total_lines += len(lines)
        file_texts[item.rel_path] = (item.kind, text)

        findings: list[Finding] = []
        findings.extend(check_budget(item.rel_path, tokens, file_budget))
        findings.extend(check_dead_paths(root_path, item.abs_path, item.rel_path, lines))
        findings.extend(check_dead_scripts(root_path, item.rel_path, lines))
        findings.extend(check_contradictions_in_file(item.rel_path, lines))
        findings.extend(check_duplicates_and_filler(item.rel_path, lines))
        findings.extend(check_boundaries(item.rel_path, item.kind, text, tokens))
        findings.extend(check_wall_of_text(item.rel_path, lines))
        findings.extend(check_secrets_and_local_paths(item.rel_path, lines))
        findings.extend(check_skill_frontmatter(item.rel_path, item.kind, text))

        if ignored:
            findings = [f for f in findings if f.rule not in ignored]

        file_reports.append(
            FileReport(
                path=item.rel_path,
                kind=item.kind,
                lines=len(lines),
                words=words,
                chars=len(text),
                tokens=tokens,
                findings=findings,
            )
        )

    cross_findings = check_cross_file_rules(root_path, file_texts, total_tokens, total_budget)
    if ignored:
        cross_findings = [f for f in cross_findings if f.rule not in ignored]

    all_findings = [f for fr in file_reports for f in fr.findings] + cross_findings
    score, grade = compute_score(all_findings)
    costs = estimate_costs(total_tokens)

    return AuditReport(
        root=str(root_path),
        files=file_reports,
        cross_file_findings=cross_findings,
        total_tokens=total_tokens,
        total_lines=total_lines,
        score=score,
        grade=grade,
        budget_file_limit=file_budget,
        budget_total_limit=total_budget,
        cost_estimates=costs,
    )
