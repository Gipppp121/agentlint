"""Output formatters: crisp terminal report, JSON, SARIF 2.1.0, and Markdown."""

from __future__ import annotations

import json
import sys
from typing import Any

from . import __version__
from .fixer import FixSummary
from .models import AuditReport, Severity
from .rules import RULE_REGISTRY


class _Ansi:
    RESET = "\x1b[0m"
    BOLD = "\x1b[1m"
    DIM = "\x1b[2m"
    RED = "\x1b[31m"
    GREEN = "\x1b[32m"
    YELLOW = "\x1b[33m"
    CYAN = "\x1b[36m"
    GRAY = "\x1b[90m"


def _use_color(color: bool | None) -> bool:
    if color is not None:
        return color
    return sys.stdout.isatty()


def _bar(value: int, maximum: int, width: int = 20) -> str:
    if maximum <= 0:
        return "░" * width
    ratio = min(1.0, value / maximum)
    filled = int(round(ratio * width))
    return "█" * filled + "░" * (width - filled)


def format_terminal(report: AuditReport, *, color: bool | None = None) -> str:
    c = _use_color(color)
    b = _Ansi.BOLD if c else ""
    d = _Ansi.DIM if c else ""
    r = _Ansi.RESET if c else ""
    red = _Ansi.RED if c else ""
    yel = _Ansi.YELLOW if c else ""
    grn = _Ansi.GREEN if c else ""
    cyn = _Ansi.CYAN if c else ""
    gry = _Ansi.GRAY if c else ""

    score_color = grn if report.score >= 85 else (yel if report.score >= 65 else red)
    lines: list[str] = []

    lines.append(f"{b}agentlint {__version__}{r}  {gry}{report.root}{r}")
    lines.append(f"{gry}{'─' * 72}{r}")

    if not report.files:
        lines.append("No agent instruction files found (AGENTS.md, CLAUDE.md, .cursorrules, SKILL.md).")
        lines.append(f"Run {b}agentlint init{r} to scaffold a lean AGENTS.md.")
        return "\n".join(lines)

    lines.append(
        f"Score: {b}{score_color}{report.score}/100 ({report.grade}){r}   "
        f"Files: {b}{len(report.files)}{r}   "
        f"Startup Context: {b}{report.total_tokens:,} tok{r} / {report.budget_total_limit:,}   "
        f"Issues: {red}{report.error_count} err{r}, {yel}{report.warning_count} warn{r}, {cyn}{report.info_count} info{r}"
    )
    lines.append("")

    lines.append(f"{b}STARTUP CONTEXT PROFILE{r}")
    lines.append(f"{gry}{'FILE':<36} {'KIND':<8} {'LINES':>6} {'TOKENS':>8}  {'BUDGET':<20}{r}")
    for fr in report.files:
        pct = int(round((fr.tokens / max(1, report.budget_file_limit)) * 100))
        bar = _bar(fr.tokens, report.budget_file_limit, width=16)
        bar_col = red if fr.tokens > report.budget_file_limit else grn
        path_disp = fr.path if len(fr.path) <= 35 else "…" + fr.path[-34:]
        lines.append(
            f"{path_disp:<36} {fr.kind:<8} {fr.lines:>6} {fr.tokens:>8,}  {bar_col}{bar}{r} {pct:>3}%"
        )

    lines.append("")
    lines.append(f"{b}ESTIMATED STARTUP CONTEXT COST (PER 1,000 AGENT TURNS){r}")
    for est in report.cost_estimates:
        lines.append(
            f"  {est.model:<20} uncached ${est.per_1k_turns_uncached_usd:>7.2f}   "
            f"prompt-cached ${est.per_1k_turns_cached_usd:>6.2f}"
        )

    all_f = report.all_findings
    lines.append("")
    if not all_f:
        lines.append(f"{grn}{b}PASS{r}  0 issues found. Instructions are lean and verified.")
        return "\n".join(lines)

    lines.append(f"{b}DIAGNOSTICS ({len(all_f)}){r}")
    for f in all_f:
        sev_col = red if f.severity == Severity.ERROR else (yel if f.severity == Severity.WARNING else cyn)
        sev_lbl = f.severity.value.upper().ljust(7)
        fix_tag = f" {grn}[fixable]{r}" if f.fixable else ""
        lines.append(
            f"  {sev_col}{sev_lbl}{r} {b}{f.rule}{r}  {f.file}:{f.line}{fix_tag}"
        )
        lines.append(f"          {f.message}")
        if f.suggestion:
            lines.append(f"          {d}fix: {f.suggestion}{r}")

    fixable_n = sum(1 for f in all_f if f.fixable)
    if fixable_n:
        lines.append("")
        lines.append(f"{gry}Tip: {fixable_n} issue(s) can be auto-cleaned with `agentlint fix --apply`.{r}")

    return "\n".join(lines)


def format_json(report: AuditReport) -> str:
    return json.dumps(report.to_dict(), indent=2)


def format_sarif(report: AuditReport) -> str:
    """Emit SARIF 2.1.0 for native GitHub Code Scanning integration."""
    rules_arr: list[dict[str, Any]] = []
    for meta in RULE_REGISTRY.values():
        rules_arr.append(
            {
                "id": meta.code,
                "name": meta.name,
                "shortDescription": {"text": meta.summary},
                "defaultConfiguration": {
                    "level": "error"
                    if meta.default_severity == Severity.ERROR
                    else ("warning" if meta.default_severity == Severity.WARNING else "note")
                },
            }
        )

    results_arr: list[dict[str, Any]] = []
    for f in report.all_findings:
        level = "error" if f.severity == Severity.ERROR else ("warning" if f.severity == Severity.WARNING else "note")
        uri = f.file if not f.file.startswith("<") else "AGENTS.md"
        results_arr.append(
            {
                "ruleId": f.rule,
                "level": level,
                "message": {"text": f"{f.message} {f.suggestion}".strip()},
                "locations": [
                    {
                        "physicalLocation": {
                            "artifactLocation": {"uri": uri},
                            "region": {"startLine": max(1, f.line)},
                        }
                    }
                ],
            }
        )

    sarif = {
        "$schema": "https://json.schemastore.org/sarif-2.1.0.json",
        "version": "2.1.0",
        "runs": [
            {
                "tool": {
                    "driver": {
                        "name": "agentlint",
                        "version": __version__,
                        "informationUri": "https://github.com/Gipppp121/agentlint",
                        "rules": rules_arr,
                    }
                },
                "results": results_arr,
            }
        ],
    }
    return json.dumps(sarif, indent=2)


def format_markdown(report: AuditReport) -> str:
    lines = [
        f"## agentlint Report — **{report.score}/100 ({report.grade})**",
        "",
        f"- **Files scanned:** {len(report.files)}",
        f"- **Startup context:** `{report.total_tokens:,}` tokens (budget: `{report.budget_total_limit:,}`)",
        f"- **Diagnostics:** {report.error_count} errors, {report.warning_count} warnings, {report.info_count} info",
        "",
        "| File | Kind | Lines | Tokens |",
        "| --- | --- | ---: | ---: |",
    ]
    for fr in report.files:
        lines.append(f"| `{fr.path}` | {fr.kind} | {fr.lines} | {fr.tokens:,} |")

    if report.all_findings:
        lines.extend(["", "| Severity | Rule | Location | Message |", "| --- | --- | --- | --- |"])
        for f in report.all_findings:
            lines.append(f"| {f.severity.value} | `{f.rule}` | `{f.file}:{f.line}` | {f.message} |")
    else:
        lines.extend(["", "All checks passed with 0 issues."])

    return "\n".join(lines)


def format_fix_summary(summary: FixSummary, *, show_diff: bool = True) -> str:
    mode = "APPLIED" if summary.applied else "DRY RUN (pass --apply to write)"
    lines = [
        f"agentlint fix — {mode}",
        f"{'─' * 64}",
    ]
    if summary.changed_files == 0:
        lines.append("No auto-fixable duplicates or filler found.")
        return "\n".join(lines)

    for fr in summary.files:
        if not fr.diff:
            continue
        pct = (fr.tokens_saved / max(1, fr.tokens_before)) * 100
        lines.append(
            f"  {fr.rel_path}: {fr.tokens_before:,} -> {fr.tokens_after:,} tok "
            f"(-{fr.tokens_saved:,} tok, -{pct:.1f}%) | "
            f"removed {fr.removed_duplicates} duplicate(s), {fr.removed_filler} filler"
        )
        if show_diff:
            lines.append(fr.diff.rstrip())

    total_pct = (summary.total_tokens_saved / max(1, summary.total_tokens_before)) * 100
    lines.append(
        f"\nTotal saved: {summary.total_tokens_saved:,} tokens (-{total_pct:.1f}%) across {summary.changed_files} file(s)."
    )
    return "\n".join(lines)
